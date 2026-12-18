# Architecture and repository analysis

## Baseline

The fork starts from upstream `Xeakaes/PcHWmonitor` commit `7d2e6c3bd88a796e16fd9eb2b0fdc94200c413e9` (v1.6.4). The baseline is preserved as a Git worktree during benchmarking.

The upstream system had two cooperating processes:

1. A Python FastAPI/Uvicorn server on port 8765 read LibreHardwareMonitor through pythonnet or its HTTP endpoint, `psutil` for disk/network, and PresentMon for FPS. `Hub` broadcast one JSON `status` WebSocket message per second.
2. A native Kotlin/Jetpack Compose Android app connected to a configured LAN/tunnel server, stored five-minute Room history, and rendered a configurable grid of generic metric cards.

### Findings that drove the redesign

| Area | Upstream behavior | Impact | Decision |
| --- | --- | --- | --- |
| Transport | Server bound `0.0.0.0` and emitted LAN discovery broadcasts | Depended on Wi-Fi and exposed the unencrypted endpoint to the LAN | Default to loopback; opt-in `--wifi-fallback`; add ADB reverse supervisor |
| Hub sampling | Sampled full hardware before checking whether any client existed | Idle CPU/memory/ETW work even with no display | Skip sampling when the connected-client set is empty |
| Sampling coupling | Hardware, system counters, and FPS were read together once per second | FPS was too slow; higher-rate polling would multiply expensive hardware reads | Separate 1 Hz `status` and target 100 ms `frame` messages |
| PresentMon schema | CSV matcher required lowercase `msBetweenPresents`; timestamp was receipt time | PresentMon 2.6.1 emits `MsBetweenPresents`; upstream produced no frames | Case-insensitive schema support, dedicated ETW session, display-cadence parsing |
| Frame statistics | Only current, mean, and 1% low | No 0.1% low, min/max, percentiles, stutter, display distinction, or graph | Deterministic statistics module with unit tests |
| LibreHardwareMonitor | Auto source constructed the adapter twice; AMD `Core (Tctl/Tdie)`, `Package`, and `Core #N` names were missed; `0` was accepted as a real reading | Extra device open and missing/invalid CPU readings | Construct once; generic sensor-name matching; reject non-positive thermal/clock/power values |
| Android dashboard | Grid of Material cards, bottom navigation, generic spacing | Not glanceable or purpose-built on a 2340x1080 phone | Dedicated AMOLED instrument layout in landscape; separate settings route |
| Android allocation model | Existing chart rings were bounded, but no frame-bucket history existed | High-rate history would grow or allocate excessively | Fixed-capacity 200 ms buckets (5 Hz) with immutable render snapshots |

### Preserved components

- FastAPI/Uvicorn WebSocket service, token auth, Origin rejection, certificate trust flow, TLS/WSS, and Cloudflare tunnel implementation.
- LibreHardwareMonitor HTTP and in-process adapters, `psutil` system adapter, and deterministic simulator.
- Existing multi-server management, server editor/QR discovery, Room heartbeat history, old card components, localization resources, and legacy settings flows.
- Original Android package ID `com.Obscrum.pchwmonitor`, allowing existing device management and history data to survive upgrades.

## Windows telemetry server

### Sampling and dispatch

`server/hub.py` owns one asyncio loop and two independent due times:

- `status` at `--interval` (default 1000 ms) runs the composite slow sampler in the default worker thread. It invokes `LhmLibAdapter.fetch`/`LhmAdapter.fetch`, then `SystemAdapter.sample`, and includes a non-advancing FPS snapshot for older clients.
- `frame` at `--frame-interval` (default 100 ms) calls the frame sampler and emits compact `FrameMessage` payloads.
- With zero registered clients, the loop waits on an event and performs no sensor or frame sampling.
- Sends to all clients use a shared timeout, skip a client already mid-send, and drop timed-out/dead sockets.

The token is checked with `hmac.compare_digest`. Loopback clients are exempt from the 10-connections/minute LAN rate limit so USB restarts cannot self-block; remote clients remain rate-limited. `_LockedSocket` serializes frame broadcasts and application-level pong replies.

### USB supervision and ADB

`server/adb_reverse.py` never starts, kills, or restarts an ADB server. Every client command explicitly includes `-P <adb-port>`.

Normal operation runs **one** persistent client process:

```text
adb.exe -P 5038 track-devices -l
```

The reader thread parses ADB's four-hex-digit length-prefixed frames. Device changes are reconciled against an optional serial allowlist. One device-independent reconcile lock prevents state overlap, and a command lock serializes short-lived `reverse` and `am start` client calls.

For each newly online selected device, the supervisor runs:

```text
adb -P <adb-port> -s <serial> reverse tcp:8765 tcp:8765
adb -P <adb-port> -s <serial> shell am start -f 0x20000000 -n com.Obscrum.pchwmonitor/.MainActivity \
  --es pchw_host 127.0.0.1 --ei pchw_port 8765 --ez pchw_usb true --es pchw_token <token>
```

Mapping refresh defaults to 15 seconds. A missing mapping is restored on the next refresh, so loss of only the reverse mapping recovers within roughly one refresh interval. A tracked USB detach removes the device link; reattach resets all retry counters, reapplies the mapping, and relaunches the activity with the current token.

Failure policy:

- Reverse mapping: `1, 2, 4, ...` seconds, capped at 30 seconds by default.
- App launch: `15, 30, 60, 120` seconds, capped at 120 seconds.
- Tracker/ADB endpoint loss: `1, 2, 4, ...` seconds, capped at 15 seconds; no tight loop.
- Every short command has a 4 second client timeout (6 seconds for `am start`); timeouts terminate/wait the child.
- On Windows, the tracker is assigned to a `KILL_ON_JOB_CLOSE` Job Object (`server/process_guard.py`). If the server crashes or its console closes, the tracker process is terminated by the kernel. Both ADB server processes observed during development (5037 and 5038) remained untouched.

`tick_once()` retains a one-shot `adb devices -l` path for tests/diagnostics, but the background supervisor uses `track-devices`, not this polling method. `/health` exposes `mode`, `adbPort`, `targetSerials`, tracker connection/restart/failure counts, and per-device retry state.

### Process cleanup

- Normal shutdown cancels the event loop, stops the tracker, removes its mappings, and stops PresentMon.
- `atexit` also registers both PresentMon and supervisor cleanup.
- Abrupt termination is covered by the Windows Job Object for long-lived children.
- PresentMon uses a dedicated ETW session and `--stop_existing_session`, so a stale session from an interrupted run can be reclaimed without touching unrelated sessions.

## Frame-statistics definitions

Let the rolling window be `W` seconds (default 30) and select the application of the newest frame in `W`. Duplicate or non-finite rows and frame times `<= 0` are discarded.

- **Current FPS:** `1000 / mean(frame_time_ms)` over the newest 0.5 seconds. If fewer than two frames exist there, use the newest two frames.
- **Average FPS:** `N / sum(frame_time_ms) * 1000 = 1000 / mean(frame_time_ms)` over the rolling window. This is the harmonic mean of instantaneous frame rate and equals presented-frame throughput.
- **Minimum / maximum FPS:** frames are grouped into non-empty one-second buckets by receive timestamp. Each bucket rate is `1000 / mean(bucket frame_time_ms)`; min and max are the extrema of those bucket rates.
- **Percentiles:** ascending nearest-rank percentile `p`: sorted index `ceil(p/100 * N) - 1`. Thus 1% low is `1000 / p99(frame_time_ms)` and 0.1% low is `1000 / p99.9(frame_time_ms)`.
- **Frame-time fields:** current mean frame time; current peak; p50, p95, p99, p99.9; sample average and peak since the previous 10 Hz cursor for the live graph.
- **Stutter:** a frame with `frame_time_ms > max(2 * p50, 33.333 ms)`. `stutterPct = stutter_count / N * 100`; the dynamic threshold is reported as `stutterThresholdMs`.
- **Displayed FPS:** when PresentMon reports `MsBetweenDisplayChange`, `displayedFps = 1000 / mean(display_change_ms)` over the recent interval. It is kept separate from application-present FPS (`MsBetweenPresents`) and is `null` when absent.
- **Stall handling:** PresentMon sampling returns `null` when no qualifying frame arrived for 2 seconds, so stale activity is not presented as current FPS.

The capture still runs PresentMon without injection. Automatic capture follows active presenting applications; `--fps-process` remains available for manual process selection.

## Protocol compatibility

`WelcomeMessage` keeps `intervalMs` and adds `frameIntervalMs` and `protocolVersion: 2`. `StatusMessage` retains every upstream field. `FrameMessage` contains `timestamp` and an `FpsInfo`; new FPS fields are optional, so older consumers ignore them via `ignoreUnknownKeys`.

Android parsing converts server timestamps from seconds to milliseconds. `MonitorController` merges a `frame` update into the most recent `SystemStatus`, preserving slow hardware fields and recording Room history only on slow status messages. A `pong` is consumed by `WebSocketClient` and never forwarded to the UI controller.

## Android application

### Connection lifecycle

`MainActivity` handles `pchw_usb` launch/new-intent extras only for loopback hosts. `MonitorViewModel.applyUsbBootstrap()` upserts the managed `USB Direct` server profile and selects it. Loopback plaintext is exempt from remote plaintext consent; a remote `ws://` endpoint still requires explicit consent.

`WebSocketClient` uses OkHttp. Loopback backoff starts at 350 ms and caps at 2 seconds; remote backoff starts at 1 second and caps at 30 seconds. After `onOpen`, it authenticates and sends a small `{"type":"ping","id":...}` every two seconds. Latency is computed from the echoed monotonic ID using `SystemClock.elapsedRealtime()`.

### Dashboard and state boundaries

- `InstrumentDashboardScreen` is the monitoring surface. It has no Material toolbar or bottom navigation.
- `InstrumentTopBar` owns the clock ticker so the root does not recompose every second for clock text.
- Slow gauges use a 180 ms `animateFloatAsState` arc animation. Numeric labels always display the measured value, never an interpolated number. Core-load and RAM/VRAM bars update directly at sensor cadence, reducing continuous frame invalidation.
- `FrameHistoryRing` stores 200 ms buckets (5 Hz), merging samples inside a bucket while retaining the bucket's peak frame time. Capacity is `historySeconds * 5` for 15/30/60/120 second choices (75-600 buckets). `snapshot()` returns bounded chronological arrays; no list grows with session duration.
- `FrameTimeGraph` draws two anti-aliased paths per redraw in `drawLine` segments: mean bucket frame time and bucket peak, making hitches visible against a dynamic ceiling of at least 33.3 ms.
- Unavailable or uninitialized values are `null` in Java/Kotlin models and render as `—`; missing sections retain an explicit unavailable label/track.
- `InstrumentWindowEffects` applies keep-awake, screen brightness, idle dimming, preferred display mode, and restores system brightness on disposal. Pixel shifting translates content by 1.5 dp on a four-position 90-second cycle.
- `InstrumentSettingsScreen` is a separate scrollable landscape route for themes, accents, graph history, units, core/storage toggles, brightness, idle dim, pixel shift, and refresh preference.

### Palette and typography

| Token | Obsidian |
| --- | --- |
| Background | `#000000` |
| Surface | `#111923` |
| Border | `#203040` |
| GPU / FPS accent | `#51E8B3` |
| CPU accent | `#66B7FF` |
| Primary text | `#F2F7FB` |
| Secondary text | `#8B9AAA` |

Cyberpunk uses cyan/plasma accents on deep violet. Minimal uses neutral monochrome accents. Sora supplies display labels and JetBrains Mono supplies tabular numeric text; both are bundled with OFL licenses.

## Why these choices

- A persistent ADB tracker directly addresses the overhead and transport faults of spawning `adb devices` every second.
- JSON over the existing authenticated WebSocket keeps protocol changes small, debuggable, and compatible with Python and Kotlin tooling. At observed traffic (~5.6 KB/s including heartbeats), binary framing would add complexity without meaningful USB savings.
- Keeping LibreHardwareMonitor, PresentMon, Room, and the existing server-management stack preserves tested functionality while replacing the bottlenecks in sampling, transport, and presentation.
- Frame data is bucketed on Android rather than sent as 1200-point arrays from Windows: the PC sends compact current/peak samples, and the phone retains only the configured history span.
