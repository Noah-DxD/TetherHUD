"""PresentMon capture and deterministic frame-time statistics.

Definitions (all statistics are scoped to the selected presentation stream in the
configured rolling window):

* Average FPS: frames / elapsed frame time = 1000 / arithmetic mean(frame ms).
  This is the harmonic mean of instantaneous application presentation rates.
* Current FPS: the same calculation over the most recent ``recent_s`` seconds
  (falling back to the last two frames), sampled by the server at 5-10 Hz.
* Min / max FPS: lowest and highest non-empty one-second bucket rates in the
  window. Bucket rates use the same 1000 / mean(frame ms) definition.
* 1% / 0.1% low FPS: 1000 / nearest-rank p99 / p99.9 frame time.  For N
  samples the nearest-rank p-th percentile is index ``ceil(p*N)-1`` in the
  ascending list.
* Stutter: a frame whose time exceeds ``max(2 * p50, 33.333 ms)``.  The
  threshold adapts to the application's own cadence while separating short
  hitches from normal 30/60/120 Hz cadence.

``msBetweenPresents`` is the application-present cadence.  When PresentMon also
reports ``msBetweenDisplayChange`` we expose ``displayedFps`` separately; it is
never substituted for the application FPS.
"""

from __future__ import annotations

import csv
import ctypes
import os
from functools import lru_cache
from bisect import bisect_right
import math
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass

import psutil

from process_guard import assign_to_cleanup_job
from schema import FpsInfo


@dataclass(frozen=True, slots=True)
class FrameRecord:
    application: str
    timestamp: float
    frame_time_ms: float
    display_time_ms: float | None = None
    process_id: int | None = None
    dropped: bool | None = None
    swap_chain: str | None = None

    @property
    def stream(self):
        return self.application, self.process_id, self.swap_chain


@lru_cache(maxsize=8)
def _header_indexes(header: tuple[str, ...]):
    # PresentMon 2.x defaults to ``MsBetweenPresents`` while 1.x and the
    # original integration used ``msBetweenPresents``.  Match case-insensitively
    # so both official schemas work without requiring a legacy metrics switch.
    normalized = [column.strip().lstrip("\ufeff").lower() for column in header]
    try:
        idx_app = normalized.index("application")
        idx_ms = normalized.index("msbetweenpresents")
    except ValueError:
        return None

    def optional(name: str) -> int | None:
        lowered = name.lower()
        return normalized.index(lowered) if lowered in normalized else None

    return (
        idx_app,
        idx_ms,
        optional("msBetweenDisplayChange"),
        optional("ProcessID"),
        optional("Dropped"),
        optional("SwapChainAddress"),
    )


def parse_csv_line(header: list[str], line: str) -> tuple[str, float] | None:
    """Backward-compatible parser returning ``(application, frame_ms)``."""
    indexes = _header_indexes(tuple(header))
    if indexes is None:
        return None
    idx_app, idx_ms, *_ = indexes
    try:
        parts = next(csv.reader([line]))
        if len(parts) <= max(idx_app, idx_ms):
            return None
        ms = float(parts[idx_ms])
    except (StopIteration, ValueError, csv.Error):
        return None
    if not math.isfinite(ms) or ms <= 0:
        return None
    return parts[idx_app], ms


def parse_csv_record(header: list[str], line: str, timestamp: float) -> FrameRecord | None:
    """Parse a PresentMon row, including optional display cadence metadata."""
    indexes = _header_indexes(tuple(header))
    if indexes is None:
        return None
    idx_app, idx_ms, idx_display, idx_pid, idx_dropped, idx_chain = indexes
    try:
        parts = next(csv.reader([line]))
        required = [idx_app, idx_ms] + [i for i in (idx_display, idx_pid, idx_dropped, idx_chain) if i is not None]
        if len(parts) <= max(required):
            return None
        frame_ms = float(parts[idx_ms])
    except (StopIteration, ValueError, csv.Error):
        return None
    if not parts[idx_app] or not math.isfinite(frame_ms) or frame_ms <= 0:
        return None

    display_ms: float | None = None
    if idx_display is not None:
        try:
            candidate = float(parts[idx_display])
            if math.isfinite(candidate) and candidate > 0:
                display_ms = candidate
        except ValueError:
            pass

    process_id: int | None = None
    if idx_pid is not None:
        try:
            process_id = int(parts[idx_pid])
        except ValueError:
            pass

    dropped: bool | None = None
    if idx_dropped is not None:
        raw_dropped = parts[idx_dropped].strip().lower()
        if raw_dropped in ("1", "true", "yes"):
            dropped = True
        elif raw_dropped in ("0", "false", "no"):
            dropped = False

    return FrameRecord(
        application=parts[idx_app],
        timestamp=timestamp,
        frame_time_ms=frame_ms,
        display_time_ms=display_ms,
        process_id=process_id,
        dropped=dropped,
        swap_chain=parts[idx_chain] if idx_chain is not None else None,
    )


def _nearest_rank(ordered: list[float], pct: float) -> float:
    """Nearest-rank percentile for an already sorted, non-empty sample."""
    idx = min(len(ordered) - 1, max(0, int(math.ceil(pct / 100.0 * len(ordered))) - 1))
    return ordered[idx]


def _percentile(values: list[float], pct: float) -> float:
    return _nearest_rank(sorted(values), pct)


def _round(value: float | None, digits: int = 1) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return round(value, digits)


def _extreme_bucket_fps(frames: list[FrameRecord]) -> tuple[float, float]:
    """Return (min, max) FPS across non-empty one-second buckets."""
    # Records arrive in timestamp order. No per-frame bucket arrays.
    bucket = math.floor(frames[0].timestamp)
    count = 0
    elapsed = 0.0
    rates = []
    for frame in frames:
        second = math.floor(frame.timestamp)
        if second != bucket:
            rates.append(1000 * count / elapsed)
            count, elapsed, bucket = 0, 0.0, second
        elapsed += frame.frame_time_ms
        count += 1
    rates.append(1000 * count / elapsed)
    return min(rates), max(rates)


def compute_frame_stats(
    records: list[FrameRecord] | deque[FrameRecord],
    now: float,
    *,
    window_s: float = 30.0,
    recent_s: float = 0.5,
    sample_since: float | None = None,
    sample_interval_s: float = 0.1,
    stall_timeout_s: float = 1.0,
    single_stream: bool = False,
) -> FpsInfo | None:
    """One stream only. The live adapter selects before calling this function."""
    start, end = now - window_s, now + 0.25
    frames = [r for r in records if start <= r.timestamp <= end]
    if len(frames) < 2:
        return None
    app = frames[-1].application
    if not single_stream:
        stream = frames[-1].stream
        frames = [r for r in frames if r.stream == stream]
    if len(frames) < 2:
        return None
    if now - frames[-1].timestamp > stall_timeout_s:
        return None

    frame_values = [record.frame_time_ms for record in frames]
    recent = []
    for record in reversed(frames):
        if record.timestamp < now - recent_s:
            break
        recent.append(record)
    current_values = [record.frame_time_ms for record in recent]
    if len(current_values) < 2:
        current_values = frame_values[-2:]

    mean_current = sum(current_values) / len(current_values)
    mean_window = sum(frame_values) / len(frame_values)
    current = 1000.0 / mean_current
    avg = 1000.0 / mean_window
    min_fps, max_fps = _extreme_bucket_fps(frames)

    ordered = sorted(frame_values)
    p50 = _nearest_rank(ordered, 50.0)
    p95 = _nearest_rank(ordered, 95.0)
    p99 = _nearest_rank(ordered, 99.0)
    p999 = _nearest_rank(ordered, 99.9)

    stutter_threshold = max(2.0 * p50, 1000.0 / 30.0)
    stutter_count = len(ordered) - bisect_right(ordered, stutter_threshold)

    since = sample_since if sample_since is not None else now - sample_interval_s
    sample_values = []
    for record in reversed(frames):
        if record.timestamp <= since:
            break
        sample_values.append(record.frame_time_ms)
    graph_frame_ms = sum(sample_values) / len(sample_values) if sample_values else None
    graph_peak_ms = max(sample_values, default=None)

    display_values = [
        record.display_time_ms for record in recent
        if not record.dropped and record.display_time_ms is not None
    ]
    displayed_fps = 1000.0 / (sum(display_values) / len(display_values)) if len(display_values) >= 2 else None

    return FpsInfo(
        name=app,
        current=_round(current),
        avg=_round(avg),
        min=_round(min_fps),
        max=_round(max_fps),
        onePercentLow=_round(1000.0 / p99),
        pointOnePercentLow=_round(1000.0 / p999),
        frameTimeMs=_round(mean_current, 2),
        frameTimePeakMs=_round(max(current_values), 2),
        graphFrameMs=_round(graph_frame_ms, 2),
        graphPeakMs=_round(graph_peak_ms, 2),
        frameTimeP50Ms=_round(p50, 2),
        frameTimeP95Ms=_round(p95, 2),
        frameTimeP99Ms=_round(p99, 2),
        frameTimeP999Ms=_round(p999, 2),
        stutterPct=_round(stutter_count / len(frames) * 100.0, 2),
        stutterCount=stutter_count,
        stutterThresholdMs=_round(stutter_threshold, 2),
        displayedFps=_round(displayed_fps),
        windowSeconds=window_s,
        sampleId=max(1, int(frames[-1].timestamp * 1000)),
    )


def compute_fps(
    entries: list[tuple[str, float, float]],
    now: float,
    interval_s: float = 2.0,
    window_s: float = 30.0,
) -> FpsInfo | None:
    """Legacy tuple-based API retained for callers and regression tests."""
    records = [FrameRecord(application=name, timestamp=ts, frame_time_ms=ms) for name, ts, ms in entries]
    return compute_frame_stats(
        records,
        now,
        window_s=window_s,
        recent_s=interval_s,
        stall_timeout_s=window_s + 1.0,
        sample_interval_s=interval_s,
    )


# These are frequent compositors, browsers, launchers and overlays, not a game
# allowlist. Explicit --fps-process always wins, including for browser games.
_BACKGROUND = frozenset("""
    dwm.exe explorer.exe shellexperiencehost.exe startmenuexperiencehost.exe
    searchhost.exe textinputhost.exe applicationframehost.exe widgets.exe
    windowsterminal.exe openconsole.exe conhost.exe
    chrome.exe firefox.exe msedge.exe msedgewebview2.exe brave.exe opera.exe
    discord.exe discordptb.exe steam.exe steamwebhelper.exe gameoverlayui.exe
    gamebar.exe gamebarftserver.exe nvcontainer.exe
    obs64.exe obs32.exe wallpaper32.exe wallpaper64.exe rtss.exe
    epicgameslauncher.exe epicwebhelper.exe ubisoftconnect.exe upc.exe
    uplaywebcore.exe chatgpt.exe codex.exe spotify.exe <unknown>
""".split()) | {"nvidia overlay.exe", "nvidia share.exe", "xbox game bar.exe", "amd ryzen master.exe"}


def _foreground_pid() -> int | None:
    if os.name != "nt":
        return None
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = ctypes.c_void_p
    hwnd = user.GetForegroundWindow()
    if not hwnd:
        return None
    pid = ctypes.c_ulong()
    user.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
    return pid.value or None


class StreamSelector:
    """Track independent PID/swap-chain streams. One owner (sample thread)."""

    def __init__(self, process_name: str | None, window: float):
        self.target = process_name.casefold() if process_name else None
        self.window = window
        self.streams = {}
        self.selected = None
        self.challenger = None
        self.challenge_start = 0.0
        self.parents = {}

    def _render_child(self, pid, foreground, now):
        # Some emulators and game launchers own the window but a child presents.
        # Query only active candidates and bound the cache across process churn.
        parent, expiry = self.parents.get(pid, (None, 0))
        if now >= expiry:
            try:
                parent = psutil.Process(pid).ppid()
            except (psutil.Error, OSError, ValueError):
                parent = None
            if len(self.parents) >= 128:
                self.parents.clear()
            self.parents[pid] = parent, now + 2.0
        return parent == foreground

    def add(self, frame: FrameRecord):
        name = frame.application.casefold()
        if self.target and name != self.target:
            return
        if not self.target and name in _BACKGROUND:
            return
        key = frame.stream
        if key not in self.streams:
            if len(self.streams) >= 64:
                oldest = min(self.streams, key=lambda k: self.streams[k][-1].timestamp)
                del self.streams[oldest]
            self.streams[key] = deque(maxlen=60000)
        frames = self.streams[key]
        if frames and frame.timestamp - frames[-1].timestamp > 1.0:
            frames.clear()
        frames.append(frame)

    def choose(self, now: float, foreground: int | None):
        scores = {}
        for key, frames in list(self.streams.items()):
            if now - frames[-1].timestamp > 1.0:
                del self.streams[key]
                continue
            while frames and frames[0].timestamp < now - self.window:
                frames.popleft()
            if not frames:
                del self.streams[key]
                continue
            if len(frames) < 2:
                continue
            count = shown = 0
            for frame in reversed(frames):
                if frame.timestamp < now - 1.0:
                    break
                count += 1
                shown += frame.display_time_ms is not None and not frame.dropped
            if count >= 2:
                focused = foreground is not None and key[1] == foreground
                if not focused and foreground and key[1] and not self.target:
                    focused = self._render_child(key[1], foreground, now)
                    if not focused and (not self.selected or self.selected[:2] != key[:2]):
                        # Do not acquire a new unrelated desktop presenter. Keep
                        # sampling a still-live selection during a focus change.
                        continue
                # A displayed chain beats a faster off-screen renderer.
                scores[key] = (focused, shown >= 2, shown, count)
        if not scores:
            self.selected = self.challenger = None
            return None
        best = max(scores, key=scores.get)
        if self.selected not in scores:
            self.challenger = None
            self.selected = best
        current = scores[self.selected]
        candidate = scores[best]
        # Never switch between unrelated background apps on a frame-rate race.
        same_pid = best[1] == self.selected[1] and best[0] == self.selected[0]
        if best == self.selected or not (same_pid or candidate[0]):
            self.challenger = None
        elif same_pid and candidate[1] == current[1] and (
            candidate[2] or candidate[3]
        ) < 1.25 * (current[2] or current[3]):
            self.challenger = None
        elif self.challenger != best:
            self.challenger = best
            self.challenge_start = now
        elif now - self.challenge_start >= 0.65:
            self.selected = best
            self.challenger = None
        return self.streams[self.selected]


class PresentMonFps:
    def __init__(
        self,
        exe_path: str,
        process_name: str | None = None,
        interval_s: float = 0.5,
        window_s: float = 30.0,
        sample_interval_s: float = 0.1,
    ):
        self._selector = StreamSelector(process_name, window_s)
        self._cached = None
        self._stream_number = 0
        self._next_start = 0.0
        self._lifecycle = threading.RLock()
        self.session = "TetherHUDTelemetry"
        self._exe_path = exe_path
        self._process_name = process_name
        self._interval_s = interval_s
        self._window_s = window_s
        self._sample_interval_s = sample_interval_s
        self._entries: deque[FrameRecord] = deque(maxlen=60000)
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._last_sample_at: float | None = None

    def start(self) -> bool:
        if self._thread and self._thread.is_alive():
            return True
        self._selector = StreamSelector(self._process_name, self._window_s)
        self._cached = None
        self._stop.clear()
        with self._lock:
            self._entries.clear()
            self._last_sample_at = None
        # Recover cleanly if a previous server/PresentMon process was killed
        # without tearing down its ETW session (common after a console close).
        cmd = [
            self._exe_path,
            "--session_name",
            self.session,
            "--no_track_gpu",
            "--no_track_input",
            "--output_stdout",
            "--no_console_stats",
            "--stop_existing_session",
        ]
        if self._process_name:
            cmd += ["--process_name", self._process_name]
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            assign_to_cleanup_job(self._proc)
        except OSError:
            self._proc = None
            return False
        self._thread = threading.Thread(target=self._read, daemon=True, name="presentmon-reader")
        self._thread.start()
        return True

    def _read(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        try:
            self._read_rows(proc.stdout)
        finally:
            with self._lock:
                self._entries.clear()
                self._last_sample_at = None
            self._stop.set()

    def _read_rows(self, stdout) -> None:
        header = None
        for raw in stdout:
            line = raw.lstrip("\ufeff").strip()
            if not line:
                continue
            if header is None or line.lower().startswith("application,"):
                if "msbetweenpresents" not in line.lower():
                    continue
                try:
                    header = tuple(next(csv.reader([line])))
                except (StopIteration, csv.Error):
                    continue
                continue
            record = parse_csv_record(header, line, time.monotonic())
            if record is not None:
                with self._lock:
                    self._entries.append(record)

    def sample(self) -> FpsInfo | None:
        now = time.monotonic()
        if self._stop.is_set():
            return None
        with self._lock:
            pending = self._entries
            self._entries = deque(maxlen=60000)
        for record in pending:
            self._selector.add(record)
        previous = self._selector.selected
        frames = self._selector.choose(now, _foreground_pid())
        if not frames:
            self._cached = None
            return None
        if previous != self._selector.selected:
            self._last_sample_at = None
            self._stream_number += 1
        elif self._last_sample_at == frames[-1].timestamp:
            return None  # do not send a duplicate point
        info = compute_frame_stats(
            frames, now, single_stream=True,
            window_s=self._window_s, recent_s=self._interval_s,
            sample_since=self._last_sample_at,
            sample_interval_s=self._sample_interval_s,
        )
        self._last_sample_at = frames[-1].timestamp
        if info is not None:
            info.streamId = self._stream_number
        self._cached = info
        return info

    def capture(self) -> FpsInfo | None:
        """Lazy start on first client and retry transient EOF with bounded frequency."""
        with self._lifecycle:
            now = time.monotonic()
            if self._proc is None or self._stop.is_set():
                if now < self._next_start:
                    return None
                if self._proc is not None:
                    self.stop()
                self._next_start = now + 10
                if not self.start():
                    return None
            return self.sample()

    def peek(self) -> FpsInfo | None:
        if self._stop.is_set() or self._last_sample_at is None or time.monotonic() - self._last_sample_at > 1:
            return None
        return self._cached

    def stop(self) -> None:
        with self._lifecycle:
            self._stop.set()
            self._next_start = 0
            self._cached = None
            proc, self._proc = self._proc, None
            if proc is not None:
                if os.name == "nt" and getattr(proc, "pid", None):
                    # Killing the reader alone can leave a kernel trace session.
                    try:
                        subprocess.run([self._exe_path, "--session_name", self.session,
                                        "--terminate_existing_session"], timeout=2, check=False,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
                if proc.stdout is not None:
                    proc.stdout.close()
            if self._thread is not None:
                self._thread.join(timeout=3)
                self._thread = None
            self._selector = StreamSelector(self._process_name, self._window_s)
