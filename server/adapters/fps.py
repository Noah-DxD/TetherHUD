"""PresentMon capture and deterministic frame-time statistics.

Definitions (all statistics are scoped to the latest application seen in the
configured rolling window):

* Average FPS: frames / elapsed frame time = 1000 / arithmetic mean(frame ms).
  This is the harmonic mean of instantaneous frame rates and matches the
  throughput a viewer actually receives.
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
import io
import math
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass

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


def _header_indexes(header: list[str]) -> tuple[int, int, int | None, int | None, int | None] | None:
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
    )


def parse_csv_line(header: list[str], line: str) -> tuple[str, float] | None:
    """Backward-compatible parser returning ``(application, frame_ms)``."""
    indexes = _header_indexes(header)
    if indexes is None:
        return None
    idx_app, idx_ms, *_ = indexes
    try:
        parts = next(csv.reader(io.StringIO(line)))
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
    indexes = _header_indexes(header)
    if indexes is None:
        return None
    idx_app, idx_ms, idx_display, idx_pid, idx_dropped = indexes
    try:
        parts = next(csv.reader(io.StringIO(line)))
        required = [idx_app, idx_ms] + [i for i in (idx_display, idx_pid, idx_dropped) if i is not None]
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
    buckets: dict[int, list[float]] = {}
    for frame in frames:
        buckets.setdefault(math.floor(frame.timestamp), []).append(frame.frame_time_ms)
    rates = [1000.0 / (sum(values) / len(values)) for values in buckets.values() if values]
    return min(rates), max(rates)


def compute_frame_stats(
    records: list[FrameRecord],
    now: float,
    *,
    window_s: float = 30.0,
    recent_s: float = 0.5,
    sample_since: float | None = None,
    sample_interval_s: float = 0.1,
    stall_timeout_s: float = 2.0,
) -> FpsInfo | None:
    """Compute all dashboard frame statistics for the latest application."""
    window = [record for record in records if record.timestamp >= now - window_s and record.timestamp <= now + 0.25]
    if not window:
        return None
    app = window[-1].application
    frames = [record for record in window if record.application == app]
    if len(frames) < 2:
        return None
    if now - frames[-1].timestamp > stall_timeout_s:
        return None

    frame_values = [record.frame_time_ms for record in frames]
    current_values = [record.frame_time_ms for record in frames if record.timestamp >= now - recent_s]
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
    stutter_count = sum(1 for value in frame_values if value > stutter_threshold)

    since = sample_since if sample_since is not None else now - sample_interval_s
    sample_values = [record.frame_time_ms for record in frames if record.timestamp > since]
    if not sample_values:
        sample_values = frame_values[-min(2, len(frame_values)):]
    graph_frame_ms = sum(sample_values) / len(sample_values)
    graph_peak_ms = max(sample_values)

    display_values = [
        record.display_time_ms
        for record in frames
        if record.display_time_ms is not None and record.timestamp >= now - recent_s
    ]
    if len(display_values) < 2:
        display_values = [record.display_time_ms for record in frames if record.display_time_ms is not None][-2:]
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
        sampleId=max(1, int(now * 1000)),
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


class PresentMonFps:
    def __init__(
        self,
        exe_path: str,
        process_name: str | None = None,
        interval_s: float = 0.5,
        window_s: float = 30.0,
        sample_interval_s: float = 0.1,
    ):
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
        self._stop.clear()
        with self._lock:
            self._entries.clear()
            self._last_sample_at = None
        # Recover cleanly if a previous server/PresentMon process was killed
        # without tearing down its ETW session (common after a console close).
        cmd = [
            self._exe_path,
            "--session_name",
            "PcHwMonitorTelemetry",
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
        if self._proc is None or self._proc.stdout is None:
            return
        header: list[str] | None = None
        for raw in self._proc.stdout:
            line = raw.lstrip("\ufeff").strip()
            if not line:
                continue
            if header is None:
                if "msbetweenpresents" not in line.lower():
                    continue
                try:
                    header = [part.strip().lstrip("\ufeff") for part in next(csv.reader(io.StringIO(line)))]
                except (StopIteration, csv.Error):
                    continue
                continue
            record = parse_csv_record(header, line, time.monotonic())
            if record is not None:
                with self._lock:
                    self._entries.append(record)
        with self._lock:
            self._entries.clear()
            self._last_sample_at = None
        self._stop.set()

    def _stat(self, now: float, *, advance: bool) -> FpsInfo | None:
        with self._lock:
            if not self._entries or self._stop.is_set():
                return None
            records = list(self._entries)
            previous = self._last_sample_at
        info = compute_frame_stats(
            records,
            now,
            window_s=self._window_s,
            recent_s=self._interval_s,
            sample_since=previous,
            sample_interval_s=self._sample_interval_s,
        )
        if info is not None and advance:
            with self._lock:
                self._last_sample_at = now
        return info

    def sample(self) -> FpsInfo | None:
        """Advance the 10 Hz sample cursor and return current frame telemetry."""
        return self._stat(time.monotonic(), advance=True)

    def peek(self) -> FpsInfo | None:
        """Read a snapshot for slow status messages without advancing the cursor."""
        return self._stat(time.monotonic(), advance=False)

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except Exception:
                proc.kill()
            try:
                if proc.stdout is not None:
                    proc.stdout.close()
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None
        self._stop.set()
