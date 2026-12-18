"""ADB reverse-port supervision for raw USB telemetry.

The common path uses one long-lived ``adb track-devices -l`` process rather
than spawning ``adb devices`` every second.  Short ADB commands are serialized,
timeout-bounded, and retried with capped exponential backoff.  The supervisor
uses the configured server port (``-P <port>``). The ADB client may auto-start its daemon.
"""

from __future__ import annotations

import logging
import os
import queue
import shlex
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping

from process_guard import assign_to_cleanup_job

logger = logging.getLogger("pchw.usb")

APP_COMPONENT = "io.github.noahdxd.tetherhud/com.Obscrum.pchwmonitor.MainActivity"


@dataclass(frozen=True, slots=True)
class AdbDevice:
    serial: str
    state: str
    model: str | None = None
    product: str | None = None
    device: str | None = None
    transport_id: str | None = None

    @property
    def transport(self):
        if self.serial.startswith("emulator-") and self.serial[9:].isdigit():
            return "emulator"
        if ":" in self.serial or self.serial.endswith("._adb-tls-connect._tcp"):
            return "network"
        return "usb"


@dataclass
class DeviceLink:
    device: AdbDevice
    reverse_ok: bool = False
    reverse_failures: int = 0
    verified_at: float | None = None
    next_reverse_at: float = 0.0
    app_launched: bool = False
    launch_failures: int = 0
    last_launch_attempt: float | None = None
    next_launch_at: float = 0.0
    last_error: str | None = None
    launch_error: str | None = None


def find_adb(
    explicit: str | None = None,
    *,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    local_app_data: str | None = None,
    home: str | None = None,
    os_name: str | None = None,
) -> str | None:
    """Locate an ADB executable across PATH and standard Android SDK layouts."""
    if explicit:
        return explicit
    env = env if env is not None else os.environ
    os_name = os_name if os_name is not None else os.name
    exe = "adb.exe" if os_name == "nt" else "adb"

    from_path = which("adb")
    if from_path:
        return from_path

    roots: list[Path] = []
    for key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = env.get(key)
        if value:
            roots.append(Path(value))
    local = local_app_data or env.get("LOCALAPPDATA")
    if local:
        roots.append(Path(local) / "Android" / "Sdk")
    user_home = home or env.get("USERPROFILE") or env.get("HOME")
    if user_home:
        roots.append(Path(user_home) / "Android" / "Sdk")

    seen: set[str] = set()
    for root in roots:
        candidate = root / "platform-tools" / exe
        key = str(candidate).lower()
        if key in seen:
            continue
        seen.add(key)
        if candidate.exists():
            return str(candidate)
    return None


def parse_adb_devices(output: str) -> list[AdbDevice]:
    """Parse ``adb devices -l`` or ``track-devices -l`` payloads."""
    devices: list[AdbDevice] = []
    for raw in output.splitlines():
        line = raw.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if state == "no" and len(parts) > 2 and parts[2] == "permissions":
            state = "no_permissions"
        attrs: dict[str, str] = {}
        for token in parts[2:]:
            if ":" in token:
                key, value = token.split(":", 1)
                attrs[key] = value
        devices.append(
            AdbDevice(
                serial=serial,
                state=state,
                model=attrs.get("model"),
                product=attrs.get("product"),
                device=attrs.get("device"),
                transport_id=attrs.get("transport_id"),
            )
        )
    return devices


def _backoff_delay(base: float, maximum: float, failures: int) -> float:
    exponent = max(0, failures - 1)
    # Cap the exponent before multiplication so long-lived failures cannot
    # overflow or produce unbounded sleeps.
    return min(maximum, base * (2 ** min(exponent, 12)))


class AdbReverseSupervisor:
    def __init__(
        self,
        port: int = 8765,
        *,
        token: str | None = None,
        adb_path: str | None = None,
        adb_port: int = 5037,
        target_serials: list[str] | tuple[str, ...] | set[str] | None = None,
        poll_interval_s: float = 1.0,
        reverse_refresh_s: float = 15.0,
        launch_retry_s: float = 15.0,
        retry_max_s: float = 30.0,
        launch_retry_max_s: float = 120.0,
        scan_retry_max_s: float = 15.0,
        command_timeout_s: float = 4.0,
        launch_app: bool = True,
        app_component: str = APP_COMPONENT,
        runner: Callable[..., subprocess.CompletedProcess] | None = None,
        tracker_factory: Callable[..., subprocess.Popen] | None = None,
        on_event: Callable[[str], None] | None = None,
    ):
        self.port = int(port)
        self.adb_port = int(adb_port)
        if not 1 <= self.adb_port <= 65535:
            raise ValueError("adb_port must be between 1 and 65535")
        self.token = token
        self.adb_path = find_adb(adb_path)
        self.target_serials = frozenset(s for s in (target_serials or ()) if s)
        self.poll_interval_s = max(0.2, poll_interval_s)
        self.reverse_refresh_s = max(0.0, reverse_refresh_s)
        self.launch_retry_s = max(0.5, launch_retry_s)
        self.retry_max_s = max(self.launch_retry_s, retry_max_s)
        self.launch_retry_max_s = max(self.launch_retry_s, launch_retry_max_s)
        self.scan_retry_max_s = max(self.poll_interval_s, scan_retry_max_s)
        self.command_timeout_s = max(0.5, command_timeout_s)
        self.launch_app = launch_app
        self.app_component = app_component
        self._runner = runner or subprocess.run
        self._tracker_factory = tracker_factory or subprocess.Popen
        self._on_event = on_event
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._run_lock = threading.RLock()
        self._reconcile_lock = threading.Lock()
        self._links: dict[str, DeviceLink] = {}
        self._seen: list[AdbDevice] = []
        self._last_scan_error: str | None = None
        self._last_scan_ok: float | None = None
        self._scan_failures = 0
        self._next_scan_at = 0.0
        self._tracker_proc = None
        self._tracker_running = False
        self._tracker_connections = 0
        self._tracker_restarts = 0
        self._last_payload_at: float | None = None

    def _emit(self, message: str, level: int = logging.INFO) -> None:
        logger.log(level, message)
        if self._on_event is not None:
            try:
                self._on_event(message)
            except Exception:
                pass

    def _command(self, args: list[str]) -> list[str]:
        assert self.adb_path is not None
        return [self.adb_path, "-P", str(self.adb_port), *args]

    def _run(self, args: list[str], timeout: float | None = None):
        """Run one bounded ADB client command; calls are serialized."""
        command = self._command(args)
        kwargs = {
            "capture_output": True,
            "text": True,
            "timeout": timeout or self.command_timeout_s,
            "check": False,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with self._run_lock:
            return self._runner(command, **kwargs)

    @staticmethod
    def _output(result) -> str:
        return ((getattr(result, "stdout", "") or "") + "\n" + (getattr(result, "stderr", "") or "")).strip()

    def _allowed(self, device: AdbDevice) -> bool:
        if self.target_serials:
            return device.serial in self.target_serials
        return device.transport == "usb"

    def _reconcile(self, all_devices: list[AdbDevice], now: float) -> dict:
        devices = [device for device in all_devices if self._allowed(device)]
        online = [device for device in devices if device.state == "device"]
        online_serials = {device.serial for device in online}
        events: list[str] = []

        with self._lock:
            self._seen = devices
            self._last_scan_error = None
            self._last_scan_ok = now
            self._scan_failures = 0
            self._next_scan_at = 0.0
            for serial in list(self._links):
                if serial not in online_serials:
                    device = self._links.pop(serial).device
                    events.append(f"USB device detached: {serial} ({device.model or 'Android'})")

        for device in sorted(online, key=lambda item: item.serial):
            if self._stop.is_set():
                break
            with self._lock:
                link = self._links.get(device.serial)
                if link and device.transport_id != link.device.transport_id:
                    link = None
                is_new = link is None
                if link is None:
                    link = DeviceLink(device=device)
                    self._links[device.serial] = link
                else:
                    link.device = device
                refresh_due = link.verified_at is None and now >= link.next_reverse_at
                if link.verified_at is not None and self.reverse_refresh_s > 0:
                    refresh_due = refresh_due or now >= link.next_reverse_at
                elif link.verified_at is not None and not link.reverse_ok:
                    refresh_due = now >= link.next_reverse_at

            if refresh_due:
                events.extend(self._apply_reverse(device, link, now))

            launch_due = False
            with self._lock:
                if self.launch_app and link.reverse_ok and not link.app_launched and now >= link.next_launch_at:
                    launch_due = True
                    link.last_launch_attempt = now
            if launch_due and not self._stop.is_set():
                events.extend(self._launch_app(device, link, now))

            if is_new:
                logger.debug("USB target attached: %s (%s)", device.serial, device.model or "Android")

        for event in events:
            self._emit(event)
        return self.snapshot()

    def _apply_reverse(self, device: AdbDevice, link: DeviceLink, now: float) -> list[str]:
        args = ["-s", device.serial, "reverse", f"tcp:{self.port}", f"tcp:{self.port}"]
        try:
            result = self._run(args)
            ok = getattr(result, "returncode", 1) == 0
            output = self._output(result)
        except Exception as exc:
            ok = False
            output = str(exc)

        events: list[str] = []
        with self._lock:
            was_ok = link.reverse_ok
            link.verified_at = now
            link.reverse_ok = ok
            if ok:
                link.reverse_failures = 0
                link.last_error = None
                link.next_reverse_at = now + self.reverse_refresh_s if self.reverse_refresh_s > 0 else float("inf")
            else:
                link.reverse_failures += 1
                link.last_error = output or "adb reverse failed"
                delay = _backoff_delay(self.poll_interval_s, self.retry_max_s, link.reverse_failures)
                link.next_reverse_at = now + delay

        if ok and not was_ok:
            events.append(f"USB reverse active: tcp:{self.port} on {device.serial} ({device.model or 'Android'})")
        elif not ok:
            failures = link.reverse_failures
            delay = max(0.0, link.next_reverse_at - now)
            # Log the first failure and exponentially spaced repeats only.
            if failures == 1 or failures in (2, 4, 8, 16, 32):
                events.append(f"USB reverse failed on {device.serial} (attempt {failures}, retry in {delay:.1f}s): {output or 'adb error'}")
        return events

    def _launch_app(self, device: AdbDevice, link: DeviceLink, now: float) -> list[str]:
        ok, output = self._launch_app_command(device)
        events: list[str] = []
        with self._lock:
            if ok:
                link.app_launched = True
                link.launch_failures = 0
                link.launch_error = None
                link.next_launch_at = 0.0
            else:
                link.app_launched = False
                link.launch_failures += 1
                link.launch_error = output or "app launch failed"
                delay = _backoff_delay(self.launch_retry_s, self.launch_retry_max_s, link.launch_failures)
                link.next_launch_at = now + delay
                logger.debug(
                    "app not launched on %s (attempt %d, retry in %.1fs): %s",
                    device.serial,
                    link.launch_failures,
                    delay,
                    output,
                )
        if ok:
            events.append(f"Telemetry app launched on {device.serial}")
        return events

    def _launch_app_command(self, device: AdbDevice) -> tuple[bool, str]:
        args = [
            "-s",
            device.serial,
            "shell",
            "am",
            "start",
            "-f",
            "0x20000000",
            "-n",
            self.app_component,
            "--es",
            "pchw_host",
            "127.0.0.1",
            "--ei",
            "pchw_port",
            str(self.port),
            "--ez",
            "pchw_usb",
            "true",
        ]
        if self.token:
            # adb shell joins argv into one command for the device shell.
            args.extend(["--es", "pchw_token", shlex.quote(self.token)])
        try:
            result = self._run(args, timeout=max(self.command_timeout_s, 6.0))
        except Exception as exc:
            return False, f"ADB launch failed ({type(exc).__name__})"
        output = self._output(result)
        if self.token:
            output = output.replace(self.token, "[redacted]")
        lowered = output.lower()
        failed = getattr(result, "returncode", 1) != 0 or any(
            marker in lowered
            for marker in (
                "error:",
                "does not exist",
                "unable to resolve intent",
                "permission denial",
                "securityexception",
            )
        )
        return not failed, output

    def tick_once(self, now: float | None = None) -> dict:
        """One-shot polling fallback, useful for diagnostics and unit tests.

        The production thread uses ``track-devices`` and does not call this for
        every device scan.
        """
        now = time.monotonic() if now is None else now
        if self.adb_path is None:
            with self._lock:
                self._last_scan_error = "adb executable not found"
                self._scan_failures += 1
                self._next_scan_at = now + _backoff_delay(self.poll_interval_s, self.scan_retry_max_s, self._scan_failures)
            return self.snapshot()
        with self._lock:
            if now < self._next_scan_at:
                return self.snapshot()
        try:
            result = self._run(["devices", "-l"])
        except Exception as exc:
            return self._record_scan_failure(f"adb devices failed: {exc}", now)
        if getattr(result, "returncode", 1) != 0:
            return self._record_scan_failure(self._output(result) or "adb devices returned an error", now)
        devices = parse_adb_devices(getattr(result, "stdout", "") or "")
        with self._reconcile_lock:
            return self._reconcile(devices, now)

    def _record_scan_failure(self, error: str, now: float) -> dict:
        with self._lock:
            self._last_scan_error = error
            self._scan_failures += 1
            delay = _backoff_delay(self.poll_interval_s, self.scan_retry_max_s, self._scan_failures)
            self._next_scan_at = now + delay
        return self.snapshot()

    def _open_tracker(self):
        assert self.adb_path is not None
        kwargs = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.DEVNULL,
            "bufsize": -1,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        command = self._command(["track-devices", "-l"])
        with self._run_lock:
            proc = self._tracker_factory(command, **kwargs)
            assign_to_cleanup_job(proc)
            return proc

    @staticmethod
    def _terminate_process(proc) -> None:
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        finally:
            stream = getattr(proc, "stdout", None)
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass

    def _stream_devices(self, proc, payload: bytes, now: float) -> None:
        devices = parse_adb_devices(payload.decode("utf-8", errors="replace"))
        with self._lock:
            self._last_payload_at = now
        with self._reconcile_lock:
            self._reconcile(devices, now)

    def _tracker_reader(self, proc, messages: queue.Queue) -> None:
        try:
            while not self._stop.is_set():
                header = proc.stdout.read(4)
                if self._stop.is_set():
                    return
                if not header:
                    raise EOFError("device tracker stream closed")
                if len(header) != 4:
                    raise ValueError(f"short tracker header: {header!r}")
                try:
                    length = int(header.decode("ascii"), 16)
                except (UnicodeDecodeError, ValueError) as exc:
                    raise ValueError(f"invalid tracker header: {header!r}") from exc
                if length < 0 or length > 1_048_576:
                    raise ValueError(f"invalid tracker payload length: {length}")
                payload = proc.stdout.read(length) if length else b""
                if len(payload) != length:
                    raise EOFError("short device tracker payload")
                messages.put(("frame", payload))
        except Exception as exc:
            if not self._stop.is_set():
                messages.put(("error", str(exc)))

    def _has_due_link(self, now: float) -> bool:
        with self._lock:
            for link in self._links.values():
                if not link.reverse_ok and now >= link.next_reverse_at:
                    return True
                if link.reverse_ok and not link.app_launched and self.launch_app and now >= link.next_launch_at:
                    return True
                if link.reverse_ok and self.reverse_refresh_s > 0 and now >= link.next_reverse_at:
                    return True
        return False

    def _tracker_loop(self) -> None:
        backoff = self.poll_interval_s
        while not self._stop.is_set():
            if self.adb_path is None:
                with self._lock:
                    self._last_scan_error = "adb executable not found"
                self._stop.wait(min(self.scan_retry_max_s, backoff))
                backoff = min(self.scan_retry_max_s, backoff * 2)
                continue

            proc = None
            reader = None
            error: str | None = None
            try:
                proc = self._open_tracker()
                with self._lock:
                    self._tracker_proc = proc
                    self._tracker_running = True
                    self._tracker_connections += 1
                messages: queue.Queue = queue.Queue()
                reader = threading.Thread(
                    target=self._tracker_reader,
                    args=(proc, messages),
                    daemon=True,
                    name="adb-track-reader",
                )
                reader.start()
                first_frame = True
                connected_at = time.monotonic()
                while not self._stop.is_set():
                    try:
                        kind, payload_or_error = messages.get(timeout=self.poll_interval_s)
                    except queue.Empty:
                        # Retry due work while the tracker stream remains open;
                        # this path never launches another adb scan subprocess.
                        now = time.monotonic()
                        if first_frame and now - connected_at > self.command_timeout_s * 2:
                            raise TimeoutError("ADB did not send its initial device list")
                        if not first_frame and self._has_due_link(now):
                            with self._lock:
                                known = list(self._seen)
                            if known:
                                with self._reconcile_lock:
                                    self._reconcile(known, now)
                        continue
                    if kind == "error":
                        raise RuntimeError(payload_or_error)
                    payload: bytes = payload_or_error
                    now = time.monotonic()
                    if first_frame:
                        targets = ", ".join(sorted(self.target_serials)) or "all"
                        self._emit(
                            f"USB tracker connected on ADB server port {self.adb_port} (targets: {targets})"
                        )
                        first_frame = False
                    backoff = self.poll_interval_s
                    self._stream_devices(proc, payload, now)
            except Exception as exc:
                error = str(exc)
            finally:
                with self._lock:
                    self._tracker_running = False
                    if self._tracker_proc is proc:
                        self._tracker_proc = None
                self._terminate_process(proc)
                if reader is not None and reader is not threading.current_thread():
                    reader.join(timeout=2.0)
                try:
                    proc.wait(timeout=1.0)
                except Exception:
                    pass

            if self._stop.is_set():
                break
            with self._lock:
                self._tracker_restarts += 1
                self._last_scan_error = error or (f"device tracker exited ({getattr(proc, 'returncode', 'unknown')})")
                self._scan_failures += 1
                delay = min(self.scan_retry_max_s, backoff)
                self._next_scan_at = time.monotonic() + delay
            logger.warning(
                "USB device tracker unavailable on ADB port %d: %s; retrying in %.1fs",
                self.adb_port,
                error or "stream ended",
                delay,
            )
            self._stop.wait(delay)
            backoff = min(self.scan_retry_max_s, backoff * 2)

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._tracker_loop, daemon=True, name="adb-device-tracker")
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            proc = self._tracker_proc
            thread, self._thread = self._thread, None
        self._terminate_process(proc)
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=self.command_timeout_s + 5.0)
        self._remove_mappings()

    def _remove_mappings(self) -> None:
        if self.adb_path is None:
            return
        with self._lock:
            serials = [serial for serial, link in self._links.items() if link.reverse_ok]
            self._links.clear()
            self._seen.clear()
        for serial in serials:
            try:
                self._run(["-s", serial, "reverse", "--remove", f"tcp:{self.port}"], timeout=2.0)
            except Exception:
                pass

    def snapshot(self) -> dict:
        with self._lock:
            states = list(self._seen)
            links = {
                serial: {
                    "reverseOk": link.reverse_ok,
                    "reverseFailures": link.reverse_failures,
                    "nextReverseRetrySeconds": (
                        round(max(0.0, link.next_reverse_at - time.monotonic()), 2)
                        if self.reverse_refresh_s or not link.reverse_ok else None
                    ),
                    "appLaunched": link.app_launched,
                    "launchFailures": link.launch_failures,
                    "nextLaunchRetrySeconds": round(max(0.0, link.next_launch_at - time.monotonic()), 2),
                    "lastError": link.last_error,
                    "launchError": link.launch_error,
                }
                for serial, link in self._links.items()
            }
            return {
                "enabled": True,
                "mode": "track-devices",
                "adb": self.adb_path,
                "adbPort": self.adb_port,
                "targetSerials": sorted(self.target_serials),
                "port": self.port,
                "trackerRunning": self._tracker_running,
                "trackerConnections": self._tracker_connections,
                "trackerRestarts": self._tracker_restarts,
                "scanFailures": self._scan_failures,
                "nextScanRetrySeconds": round(max(0.0, self._next_scan_at - time.monotonic()), 2),
                "lastScanOk": self._last_scan_ok,
                "lastPayloadAt": self._last_payload_at,
                "error": self._last_scan_error,
                "devices": [
                    {
                        "serial": device.serial,
                        "transport": device.transport,
                        "state": device.state,
                        "model": device.model,
                        "product": device.product,
                        "transportId": device.transport_id,
                        **links.get(
                            device.serial,
                            {
                                "reverseOk": False,
                                "reverseFailures": 0,
                                "nextReverseRetrySeconds": 0.0,
                                "appLaunched": False,
                                "launchFailures": 0,
                                "nextLaunchRetrySeconds": 0.0,
                                "lastError": None,
                                "launchError": None,
                            },
                        ),
                    }
                    for device in states
                ],
            }
