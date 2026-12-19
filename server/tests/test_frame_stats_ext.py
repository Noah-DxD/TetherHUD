import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from adapters.fps import FrameRecord, PresentMonFps, StreamSelector, compute_frame_stats, parse_csv_record  # noqa: E402
from adapters.simulator import Simulator  # noqa: E402
from hub import Hub  # noqa: E402
from schema import FpsInfo, StatusMessage  # noqa: E402


def _records(count=1000, start=100.0, end=110.0):
    step = (end - start) / count
    return [FrameRecord("game.exe", start + i * step, 10.0) for i in range(count)]


def test_complete_frame_statistics_and_nearest_rank_lows():
    records = _records()
    # 1000 frames: 1.1% at 50 ms and two worst frames at 100 ms.
    for index in range(500, 511):
        records[index] = FrameRecord("game.exe", records[index].timestamp, 50.0)
    records[700] = FrameRecord("game.exe", records[700].timestamp, 100.0)
    records[701] = FrameRecord("game.exe", records[701].timestamp, 100.0)
    later_app = FrameRecord("other.exe", 110.1, 5.0)
    info = compute_frame_stats(records + [later_app], now=110.2, window_s=30.0, recent_s=0.5, sample_since=110.05)
    # Latest application is other.exe; use an actual game-focused assertion below.
    assert info is None or info.name == "other.exe"

    info = compute_frame_stats(records, now=110.2, window_s=30.0, recent_s=0.5, sample_since=110.05)
    assert info is not None
    assert info.name == "game.exe"
    ordered = sorted(record.frame_time_ms for record in records)
    assert info.frameTimeP50Ms == round(ordered[499], 2)
    assert info.frameTimeP95Ms == round(ordered[949], 2)
    assert info.frameTimeP99Ms == 50.0
    assert info.frameTimeP999Ms == 100.0
    assert info.onePercentLow == 20.0
    assert info.pointOnePercentLow == 10.0
    assert info.current == 100.0
    assert 30.0 < info.avg < 100.0
    assert info.min is not None and info.max is not None and info.min < info.max
    assert info.stutterThresholdMs == 33.33
    assert info.stutterCount == 13
    assert abs(info.stutterPct - 1.3) < 0.001
    assert info.graphFrameMs is None and info.graphPeakMs is None
    assert info.sampleId is not None and info.windowSeconds == 30.0


def test_display_fps_is_separate_from_application_present_fps():
    records = [
        FrameRecord("game.exe", 10.0 + i / 60.0, 16.667, display_time_ms=33.333)
        for i in range(120)
    ]
    info = compute_frame_stats(records, now=10.0 + 119 / 60.0 + 0.01, recent_s=0.5)
    assert info is not None
    assert 59.0 < info.current < 61.0
    assert 29.0 < info.displayedFps < 31.0


def test_parse_csv_record_reads_display_pid_and_dropped():
    header = "Application,ProcessID,SwapChainAddress,Runtime,msBetweenPresents,msBetweenDisplayChange,Dropped".split(",")
    row = "game.exe,4321,0x1,DXGI,8.33,16.67,1"
    record = parse_csv_record(header, row, 12.5)
    assert record == FrameRecord("game.exe", 12.5, 8.33, 16.67, 4321, True, "0x1")
    assert parse_csv_record(header, "bad,row", 1.0) is None


def test_parse_csv_record_accepts_presentmon_v2_capitalized_schema():
    header = (
        "Application,ProcessID,SwapChainAddress,PresentRuntime,MsBetweenPresents,"
        "MsBetweenDisplayChange,PresentMode"
    ).split(",")
    row = "ChatGPT.exe,22404,0x2458E861BB0,DXGI,30.3656,29.9994,Composed: Flip"
    record = parse_csv_record(header, row, 1.0)
    assert record is not None
    assert record.application == "ChatGPT.exe"
    assert record.frame_time_ms == 30.3656
    assert record.display_time_ms == 29.9994
    assert record.process_id == 22404


def test_stalled_presentmon_stream_stops_reporting_stale_fps():
    adapter = PresentMonFps("presentmon.exe")
    adapter._entries.append(FrameRecord("game.exe", 1.0, 16.7))
    adapter._entries.append(FrameRecord("game.exe", 1.1, 16.7))
    assert adapter.sample() is None


def test_simulator_frame_stream_exposes_all_dashboard_fields():
    sim = Simulator(seed=3)
    info = sim.sample_frame()
    assert info is not None
    assert info.current is not None and info.avg is not None
    assert info.min is not None and info.max is not None
    assert info.onePercentLow is not None and info.pointOnePercentLow is not None
    assert info.graphFrameMs is not None and info.graphPeakMs is not None
    assert info.displayedFps is not None and info.stutterThresholdMs is not None


def feed(selector, now, pid, count, name="game.exe", chain="main", displayed=True):
    for i in range(count):
        selector.add(FrameRecord(name, now - (count - i) * .001, 10, 10 if displayed else None,
                                 pid, not displayed, chain))


def test_foreground_switch_grace_and_swap_chain_isolation():
    selector = StreamSelector(None, 30)
    for now in [1, 1.3, 1.5, 1.8, 2.5]:
        feed(selector, now, 1, 20)
        feed(selector, now, 1, 60, chain="offscreen", displayed=False)
        feed(selector, now, 2, 40)
        feed(selector, now, 3, 100, "Discord.exe")
        focus = {1: 1, 1.3: 2, 1.5: 3, 1.8: 2, 2.5: 2}[now]
        selected = selector.choose(now, focus)
        assert {f.swap_chain for f in selected} == {"main"}
        assert {f.process_id for f in selected} == {2 if now == 2.5 else 1}
    feed(selector, 3.6, 4, 20, "emulator.exe")
    assert selector.choose(3.6, 4)[-1].application == "emulator.exe"
    assert selector.choose(4.7, 4) is None


def test_manual_browser_and_expired_display_cadence():
    selector = StreamSelector("Chrome.exe", 30)
    feed(selector, 1, 1, 20, "chrome.exe")
    feed(selector, 1.8, 1, 20, "chrome.exe", displayed=False)
    feed(selector, 1.8, 2, 40)
    stats = compute_frame_stats(selector.choose(1.8, 2), 1.8)
    assert stats.name == "chrome.exe" and stats.displayedFps is None
    assert stats.current == 100


def test_no_auto_capture_of_background_utility_or_telemetry_window(monkeypatch):
    selector = StreamSelector(None, 30)
    monkeypatch.setattr(selector, "_render_child", lambda pid, foreground, now: pid == 88)
    feed(selector, 10, 42, 30, "AMD Ryzen Master.exe")
    feed(selector, 10, 44, 60, "unrelated.exe")
    assert selector.choose(10, 42) is None
    feed(selector, 10, 88, 30, "emulator-render.exe")
    assert selector.choose(10, 42)[-1].process_id == 88
    manual = StreamSelector("AMD Ryzen Master.exe", 30)
    feed(manual, 10, 42, 30, "AMD Ryzen Master.exe")
    assert manual.choose(10, 44)[-1].process_id == 42


def test_focused_windows_terminal_does_not_replace_a_game_or_start_capture():
    auto = StreamSelector(None, 30)
    feed(auto, 10, 4, 10, "WindowsTerminal.exe")
    assert auto.choose(10, 4) is None
    feed(auto, 10, 42, 60, "game.exe")
    assert auto.choose(10, 42)[-1].process_id == 42
    for now in (10.1, 10.9):
        feed(auto, now, 4, 10, "WindowsTerminal.exe")
        feed(auto, now, 42, 60, "game.exe")
        assert auto.choose(now, 4)[-1].process_id == 42
    manual = StreamSelector("windowsterminal.exe", 30)
    feed(manual, 10, 4, 10, "WindowsTerminal.exe")
    assert manual.choose(10, 4)[-1].process_id == 4


def test_slow_sensor_cannot_block_fast_frames():
    import time
    import json

    def blocked():
        time.sleep(.35)
        return StatusMessage(timestamp=1)

    async def run():
        ws = FakeWs()
        hub = Hub(blocked, frame_sample=lambda: FpsInfo(current=60), frame_interval_ms=50)
        hub.register(ws)
        task = asyncio.create_task(hub.tick_forever())
        await asyncio.sleep(.65)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        kinds = [json.loads(p)["type"] for p in ws.sent]
        assert kinds.index("status") >= 3
        assert kinds.count("frame") >= 9

    asyncio.run(run())


class FakeWs:
    def __init__(self):
        self.sent = []

    async def send_text(self, payload):
        self.sent.append(payload)

    async def close(self, code=1000, reason=None):
        pass


def test_hub_decouples_frame_updates_and_stops_sampling_without_clients():
    slow_calls = 0
    frame_calls = 0

    def slow_sample():
        nonlocal slow_calls
        slow_calls += 1
        return StatusMessage(timestamp=1, available=True)

    def frame_sample():
        nonlocal frame_calls
        frame_calls += 1
        return FpsInfo(name="game.exe", current=120.0, avg=118.0, onePercentLow=90.0, pointOnePercentLow=70.0)

    async def run():
        hub = Hub(slow_sample, interval_ms=1000, frame_sample=frame_sample, frame_interval_ms=100)
        task = asyncio.create_task(hub.tick_forever())
        await asyncio.sleep(0.16)
        assert slow_calls == 0 and frame_calls == 0  # zero connected clients
        ws = FakeWs()
        hub.register(ws)
        await asyncio.sleep(0.38)
        hub.unregister(ws)
        frozen_slow, frozen_frames = slow_calls, frame_calls
        await asyncio.sleep(0.22)
        assert slow_calls == frozen_slow and frame_calls == frozen_frames
        assert frozen_slow == 1
        assert frozen_frames >= 3

        retry_ws = FakeWs()
        hub.register(retry_ws)
        await asyncio.sleep(0.34)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        import json
        kinds = [json.loads(payload)["type"] for payload in retry_ws.sent]
        assert "status" in kinds and kinds.count("frame") >= 2

    asyncio.run(run())


def test_exited_process_cannot_leave_live_display_or_mix_with_new_pid():
    frames = [
        FrameRecord("game.exe", 1.0, 100, 100, 1, False, "a"),
        FrameRecord("game.exe", 1.1, 100, 100, 1, False, "a"),
        FrameRecord("game.exe", 1.2, 10, 5, 2, True, "b"),
        FrameRecord("game.exe", 1.3, 10, 5, 2, True, "b"),
    ]
    info = compute_frame_stats(frames, 1.4)
    assert info.avg == 100
    assert info.displayedFps is None
    assert compute_frame_stats(frames, 2.4) is None


def test_frame_reader_retries_after_transient_start_failure(monkeypatch):
    from unittest.mock import Mock

    reader = PresentMonFps("missing")
    clock = Mock(return_value=100.0)
    monkeypatch.setattr("adapters.fps.time.monotonic", clock)
    start = Mock(return_value=False)
    monkeypatch.setattr(reader, "start", start)
    for _ in range(10):
        assert reader.capture() is None
    assert start.call_count == 1
    clock.return_value += 11.0
    assert reader.capture() is None
    assert start.call_count == 2
