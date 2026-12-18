import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from adb_reverse import AdbReverseSupervisor, find_adb, parse_adb_devices  # noqa: E402


DEVICES_OUTPUT = """* daemon started successfully
List of devices attached
R5CT111 device product:a54x model:SM_A546B device:a54 transport_id:1
SECOND_PHONE device product:phone model:Pixel_9 device:phone transport_id:2
OFFLINE123 offline transport_id:3
UNAUTH456 unauthorized usb:1-2 transport_id:4
"""


class FakeRunner:
    def __init__(self):
        self.calls = []
        self.devices_output = DEVICES_OUTPUT
        self.fail_reverse = set()
        self.fail_launch = set()

    def __call__(self, command, **kwargs):
        self.calls.append(list(command))
        assert command[1:3] == ["-P", command[2]], command
        args = command[3:]
        if args == ["devices", "-l"]:
            return subprocess.CompletedProcess(command, 0, self.devices_output, "")
        serial = args[1] if len(args) > 1 and args[0] == "-s" else None
        if len(args) >= 4 and args[2] == "reverse" and args[3] != "--remove":
            if serial in self.fail_reverse:
                return subprocess.CompletedProcess(command, 1, "", "device unauthorized")
            return subprocess.CompletedProcess(command, 0, f"{args[3]} -> {args[4]}", "")
        if len(args) >= 4 and args[2] == "reverse" and args[3] == "--remove":
            return subprocess.CompletedProcess(command, 0, "", "")
        if "am" in args and "start" in args:
            if serial in self.fail_launch:
                return subprocess.CompletedProcess(command, 0, "Error: Activity class does not exist.", "")
            return subprocess.CompletedProcess(command, 0, "Starting: Intent { cmp=io.github.noahdxd.tetherhud/com.Obscrum.pchwmonitor.MainActivity }", "")
        raise AssertionError(f"unexpected adb command: {command}")


def test_parse_devices_retains_states_and_metadata():
    devices = parse_adb_devices(DEVICES_OUTPUT)
    assert [device.serial for device in devices] == ["R5CT111", "SECOND_PHONE", "OFFLINE123", "UNAUTH456"]
    assert devices[0].model == "SM_A546B"
    assert devices[0].transport_id == "1"
    assert devices[2].state == "offline"
    assert devices[3].state == "unauthorized"


def test_find_adb_checks_explicit_path_then_path_then_sdk(tmp_path):
    assert find_adb("custom-adb", env={}, which=lambda _: None) == "custom-adb"
    assert find_adb(env={}, which=lambda name: r"C:\Android\adb.exe") == r"C:\Android\adb.exe"

    sdk = tmp_path / "sdk"
    platform_tools = sdk / "platform-tools"
    platform_tools.mkdir(parents=True)
    adb = platform_tools / "adb.exe"
    adb.write_text("stub")
    found = find_adb(env={"ANDROID_HOME": str(sdk)}, which=lambda _: None, os_name="nt")
    assert Path(found) == adb
    assert find_adb(env={}, which=lambda _: None, local_app_data=str(tmp_path / "missing"), home=str(tmp_path), os_name="nt") is None


def test_supervisor_reverses_and_launches_all_authorized_devices_only():
    runner = FakeRunner()
    supervisor = AdbReverseSupervisor(8765, token="secret-token", adb_path="adb", runner=runner)

    snapshot = supervisor.tick_once(now=10.0)

    assert snapshot["error"] is None
    links = {device["serial"]: device for device in snapshot["devices"]}
    assert links["R5CT111"]["reverseOk"] is True
    assert links["R5CT111"]["appLaunched"] is True
    assert links["SECOND_PHONE"]["reverseOk"] is True
    assert links["OFFLINE123"]["reverseOk"] is False
    assert links["UNAUTH456"]["reverseOk"] is False

    reverse_calls = [call for call in runner.calls if "reverse" in call and "--remove" not in call]
    assert reverse_calls == [
        ["adb", "-P", "5037", "-s", "R5CT111", "reverse", "tcp:8765", "tcp:8765"],
        ["adb", "-P", "5037", "-s", "SECOND_PHONE", "reverse", "tcp:8765", "tcp:8765"],
    ]
    launches = [call for call in runner.calls if "am" in call and "start" in call]
    assert len(launches) == 2
    assert "secret-token" in launches[0]
    assert "pchw_usb" in launches[0]
    assert "127.0.0.1" in launches[0]
    assert not any("OFFLINE123" in call or "UNAUTH456" in call for call in runner.calls)


def test_supervisor_refreshes_mapping_without_relaunching_app():
    runner = FakeRunner()
    supervisor = AdbReverseSupervisor(8765, adb_path="adb", runner=runner, reverse_refresh_s=5.0)
    supervisor.tick_once(now=10.0)
    runner.calls.clear()

    supervisor.tick_once(now=12.0)
    assert runner.calls == [["adb", "-P", "5037", "devices", "-l"]]

    runner.calls.clear()
    supervisor.tick_once(now=15.5)
    reverse_calls = [call for call in runner.calls if "reverse" in call]
    launches = [call for call in runner.calls if "am" in call and "start" in call]
    assert len(reverse_calls) == 2
    assert launches == []


def test_supervisor_reapplies_and_relaunches_after_unplug_replug():
    runner = FakeRunner()
    supervisor = AdbReverseSupervisor(8765, adb_path="adb", runner=runner)
    supervisor.tick_once(now=10.0)

    runner.devices_output = "List of devices attached\nSECOND_PHONE device product:phone model:Pixel_9 device:phone transport_id:2\n"
    detached = supervisor.tick_once(now=11.0)
    assert {device["serial"] for device in detached["devices"]} == {"SECOND_PHONE"}

    runner.calls.clear()
    runner.devices_output = DEVICES_OUTPUT
    reattached = supervisor.tick_once(now=12.0)
    assert {device["serial"] for device in reattached["devices"] if device["appLaunched"]} == {"R5CT111", "SECOND_PHONE"}
    launches = [call for call in runner.calls if "am" in call and "start" in call]
    assert len(launches) == 1 and "R5CT111" in launches[0]


def test_failed_reverse_retries_then_launches():
    runner = FakeRunner()
    runner.fail_reverse.add("R5CT111")
    supervisor = AdbReverseSupervisor(8765, adb_path="adb", runner=runner)
    first = supervisor.tick_once(now=10.0)
    first_device = next(device for device in first["devices"] if device["serial"] == "R5CT111")
    assert first_device["reverseOk"] is False
    assert first_device["appLaunched"] is False
    assert first_device["lastError"] == "device unauthorized"

    runner.fail_reverse.clear()
    runner.calls.clear()
    second = supervisor.tick_once(now=11.0)
    second_device = next(device for device in second["devices"] if device["serial"] == "R5CT111")
    assert second_device["reverseOk"] is True
    assert second_device["appLaunched"] is True
    assert any("am" in call and "start" in call for call in runner.calls)


def test_missing_app_launch_is_retried_after_backoff():
    runner = FakeRunner()
    runner.fail_launch.add("R5CT111")
    supervisor = AdbReverseSupervisor(8765, adb_path="adb", runner=runner, launch_retry_s=15.0)
    supervisor.tick_once(now=10.0)
    device = next(d for d in supervisor.snapshot()["devices"] if d["serial"] == "R5CT111")
    assert device["reverseOk"] is True
    assert device["appLaunched"] is False
    assert "does not exist" in device["launchError"]

    runner.calls.clear()
    supervisor.tick_once(now=12.0)
    assert not any("am" in call and "start" in call and "R5CT111" in call for call in runner.calls)

    runner.fail_launch.clear()
    supervisor.tick_once(now=26.0)
    device = next(d for d in supervisor.snapshot()["devices"] if d["serial"] == "R5CT111")
    assert device["appLaunched"] is True


def test_configurable_adb_port_and_explicit_physical_serial_target():
    runner = FakeRunner()
    supervisor = AdbReverseSupervisor(
        8765,
        token="physical-token",
        adb_path="adb",
        adb_port=5038,
        target_serials=["R5CT111"],
        runner=runner,
    )
    snapshot = supervisor.tick_once(now=10.0)
    assert snapshot["adbPort"] == 5038
    assert snapshot["targetSerials"] == ["R5CT111"]
    assert [device["serial"] for device in snapshot["devices"]] == ["R5CT111"]
    assert all(call[:3] == ["adb", "-P", "5038"] for call in runner.calls)
    assert not any("SECOND_PHONE" in call for call in runner.calls)
    assert runner.calls[0] == ["adb", "-P", "5038", "devices", "-l"]
    assert any(call[3:] == ["-s", "R5CT111", "reverse", "tcp:8765", "tcp:8765"] for call in runner.calls)
    assert any("-s" in call and "R5CT111" in call and "am" in call for call in runner.calls)


def test_reverse_failure_uses_capped_exponential_backoff_without_tight_retries():
    runner = FakeRunner()
    runner.fail_reverse.add("R5CT111")
    supervisor = AdbReverseSupervisor(
        8765,
        adb_path="adb",
        adb_port=5038,
        target_serials=["R5CT111"],
        runner=runner,
        poll_interval_s=1.0,
        retry_max_s=3.0,
    )
    supervisor.tick_once(now=10.0)
    assert supervisor._links["R5CT111"].reverse_failures == 1
    assert supervisor._links["R5CT111"].next_reverse_at == 11.0

    runner.calls.clear()
    supervisor.tick_once(now=10.5)
    assert not any("reverse" in call for call in runner.calls)  # inside backoff window
    assert not any("am" in call for call in runner.calls)

    supervisor.tick_once(now=11.0)
    reverse_calls = [call for call in runner.calls if "reverse" in call]
    assert len(reverse_calls) == 1
    assert supervisor._links["R5CT111"].reverse_failures == 2
    assert supervisor._links["R5CT111"].next_reverse_at == 13.0

    runner.calls.clear()
    supervisor.tick_once(now=12.9)
    assert not any("reverse" in call for call in runner.calls)


def test_scan_failure_backoff_is_bounded_and_skips_subprocesses_inside_window():
    runner = FakeRunner()
    original = runner.__call__

    def failing_devices(command, **kwargs):
        args = command[3:]
        if args == ["devices", "-l"]:
            runner.calls.append(list(command))
            return subprocess.CompletedProcess(command, 1, "", "protocol fault")
        return original(command, **kwargs)

    supervisor = AdbReverseSupervisor(
        8765,
        adb_path="adb",
        adb_port=5038,
        runner=failing_devices,
        poll_interval_s=1.0,
        scan_retry_max_s=4.0,
    )
    first = supervisor.tick_once(now=10.0)
    assert first["scanFailures"] == 1
    assert first["error"] == "protocol fault"
    assert len(runner.calls) == 1

    supervisor.tick_once(now=10.5)
    assert len(runner.calls) == 1

    second = supervisor.tick_once(now=11.0)
    assert second["scanFailures"] == 2
    assert len(runner.calls) == 2
    supervisor.tick_once(now=12.5)
    assert len(runner.calls) == 2  # second failure backs off for 2 seconds
    supervisor.tick_once(now=13.0)
    assert len(runner.calls) == 3


def test_adb_commands_are_serialized_across_threads():
    active = 0
    maximum = 0
    guard = threading.Lock()

    def runner(command, **kwargs):
        nonlocal active, maximum
        with guard:
            active += 1
            maximum = max(maximum, active)
        time.sleep(0.03)
        with guard:
            active -= 1
        args = command[3:]
        if "am" in args:
            return subprocess.CompletedProcess(command, 0, "Starting: Intent", "")
        if "reverse" in args:
            return subprocess.CompletedProcess(command, 0, "8765", "")
        return subprocess.CompletedProcess(command, 0, DEVICES_OUTPUT, "")

    supervisor = AdbReverseSupervisor(
        8765,
        adb_path="adb",
        adb_port=5038,
        target_serials=["R5CT111"],
        runner=runner,
        command_timeout_s=1.0,
    )
    threads = [threading.Thread(target=supervisor.tick_once) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=3)
    assert all(not thread.is_alive() for thread in threads)
    assert maximum == 1
    assert supervisor.snapshot()["devices"][0]["reverseOk"] is True


class FakeTracker:
    def __init__(self, payload: bytes):
        import io

        size = f"{len(payload):04x}".encode("ascii")
        self.stdout = io.BytesIO(size + payload)
        self.returncode = None
        self.terminated = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 1

    def wait(self, timeout=None):
        return self.returncode if self.returncode is not None else 1

    def kill(self):
        self.terminate()


def test_persistent_tracker_uses_one_stream_and_cleans_up_on_stop():
    runner = FakeRunner()
    payload = b"R5CT111 device product:a54x model:SM_A546B device:a54 transport_id:1\r"
    trackers = []

    def factory(command, **kwargs):
        tracker = FakeTracker(payload)
        trackers.append((list(command), tracker))
        return tracker

    supervisor = AdbReverseSupervisor(
        8765,
        token="tok",
        adb_path="adb",
        adb_port=5038,
        target_serials=["R5CT111"],
        runner=runner,
        tracker_factory=factory,
        poll_interval_s=0.2,
        scan_retry_max_s=0.2,
    )
    supervisor.start()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        snapshot = supervisor.snapshot()
        if snapshot["devices"] and snapshot["devices"][0]["appLaunched"]:
            break
        time.sleep(0.01)
    snapshot = supervisor.snapshot()
    assert snapshot["devices"][0]["reverseOk"] is True
    assert snapshot["devices"][0]["appLaunched"] is True
    assert trackers[0][0] == ["adb", "-P", "5038", "track-devices", "-l"]
    assert not any(call[3:5] == ["devices", "-l"] for call in runner.calls)

    supervisor.stop()
    assert trackers[0][1].terminated is True
    assert supervisor.snapshot()["trackerRunning"] is False
    assert any("reverse" in call and "--remove" in call for call in runner.calls)


def test_network_and_emulator_require_explicit_selection():
    runner = FakeRunner()
    runner.devices_output = "emulator-5554 device transport_id:5\n192.0.2.1:5555 device transport_id:6"
    assert not AdbReverseSupervisor(adb_path="adb", runner=runner).tick_once()["devices"]
    assert len(runner.calls) == 1
    allowed = AdbReverseSupervisor(adb_path="adb", runner=runner, target_serials=["emulator-5554"])
    assert allowed.tick_once()["devices"][0]["transport"] == "emulator"


def test_replacement_transport_relaunches_without_intermediate_offline():
    runner = FakeRunner()
    agent = AdbReverseSupervisor(adb_path="adb", runner=runner, reverse_refresh_s=0)
    agent.tick_once(now=10)
    runner.calls.clear()
    runner.devices_output = DEVICES_OUTPUT.replace("transport_id:1", "transport_id:9")
    agent.tick_once(now=11)
    assert len([cmd for cmd in runner.calls if "am" in cmd]) == 1
    assert agent.snapshot()["devices"][0]["nextReverseRetrySeconds"] is None
