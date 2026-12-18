# Benchmark and validation report

All figures below are measured on the stated test setup unless explicitly labeled as an estimate or untested. The JSON inputs for the Windows comparisons are also in [`outputs/benchmarks/`](../outputs/benchmarks/).

## Test setup

| Component | Measured configuration |
| --- | --- |
| PC | AMD Ryzen 5 5600X, NVIDIA GeForce RTX 2060, 15.9 GB visible RAM, Windows build 10.0.26300, Python 3.11.9 |
| Phone | Samsung Galaxy A54 `SM-A546B`, serial `DEVICE_SERIAL`, Android 15, 2340x1080, density 450 dpi, 8 GB class device |
| USB/ADB | Platform-tools ADB client 35.0.2, isolated ADB server on port 5038, physical-device serial allowlist |
| PC runtime | LibreHardwareMonitor v0.9.4 .NET Framework 4.7.2 (in-process), PresentMon v2.6.1 x64, non-elevated benchmark process |
| Android deliverable | Release 2.0.0 (versionCode 20), R8 minified, signed, 180 ms gauge arc animation, 5 Hz graph buckets |
| Upstream comparison | Unmodified `origin/main` `7d2e6c3`, run sequentially in an isolated worktree |

CPU percentages below are **percent of one logical CPU**, including the Python server and child helper processes. Ryzen 5 5600X has 12 logical processors, so 1% of one logical processor is about 0.083% aggregate CPU time across the CPU.

## Windows server: idle and connected

### Simulation workload

Each server ran alone, had 6 seconds idle followed by a 10-second authenticated client session, and emitted at its native cadence. The benchmark client measured receive-cadence and bytes itself.

| Metric | Upstream | System Telemetry 2.0 | Change |
| --- | ---: | ---: | ---: |
| Idle CPU, one logical core | 0.000% | 0.000% | Both below 6 s timer-reporting resolution |
| Idle RSS | 65.32 MB | 63.23 MB | -3.2% |
| Connected CPU, one logical core | 0.468% | 2.188% | Added 1 Hz->~9 Hz frame stream |
| Connected RSS | 65.62 MB | 64.61 MB | -1.5% |
| Payload bandwidth, incl. 2 s app heartbeat | 0.89 KB/s | 5.64 KB/s | 6.3x |
| Status messages / 10 s | 9 | 10 | Preserved cadence |
| Independent frame messages / 10 s | 0 | 91 | New frame pipeline |
| Frame-arrival mean / p95 / max | n/a | 110.98 / 125.07 / 126.13 ms | 9.01 Hz mean, inside 5-10 Hz target |
| App ping RTT p50 / p95 | n/a | 0.322 / 0.658 ms | Localhost client to server |

The 10 ms frame send target runs at about 9 Hz on this Windows Python build because Windows asyncio timer resolution adds roughly 11-15 ms to 100 ms waits. It remains within the requested 5-10 Hz range. The idle numbers are below OS process-time resolution; deterministic hub tests separately verify that the sample callback is invoked **zero times** while the connected-client set is empty.

### Real LibreHardwareMonitor + PresentMon workload

Both servers used the same real LHM library and official PresentMon binary. No application was actively presenting frames during the automated 12-second capture window, so both runs carried the helper-process cost but emitted no frame messages. That is intentional behavior rather than fabricated FPS.

| Metric | Upstream | System Telemetry 2.0 | Notes |
| --- | ---: | ---: | --- |
| Idle CPU, one logical core | 2.534% | 0.000% | New server performs no sampling without a client |
| Idle RSS, including PresentMon | 144.07 MB | 140.39 MB | PresentMon helper child included |
| Connected CPU, one logical core | 2.341% | 5.852% | New PresentMon session active; ~0.29% aggregate across 12 logical CPUs |
| Connected RSS, including PresentMon | 150.39 MB | 150.52 MB | Essentially unchanged |
| Ping RTT p50 / p95 / max | n/a | 0.523 / 0.741 / 1.023 ms | 20 samples |

Real-hardware smoke validation on the same PC detected `AMD Ryzen 5 5600X`, `NVIDIA GeForce RTX 2060`, GPU temperatures/hotspot/clocks/power, RAM, and GPU fans through LHM. Because the shell was not elevated, CPU Tctl/package/clock values were uninitialized; the final adapter reports them as `null` rather than 0. In a separate live smoke session with an active presenting application, PresentMon produced:

```text
frame messages x19 ok: current=30.9 display=30.9 p99.9=50.47 ms
```

`current` was derived from `MsBetweenPresents`; `displayedFps` was derived separately from `MsBetweenDisplayChange`. Unmodified upstream produced zero frames on the same PresentMon 2.6.1 binary because its CSV header uses capitalized `MsBetweenPresents`.

## Frame statistics verification

The deterministic 1000-frame test dataset contains 987 frames at 10 ms, 11 frames at 50 ms, and two frames at 100 ms. The test asserts:

| Statistic | Expected / measured |
| --- | ---: |
| Nearest-rank p99 frame time | 50.00 ms |
| 1% low FPS (`1000 / p99`) | 20.0 FPS |
| Nearest-rank p99.9 frame time | 100.00 ms |
| 0.1% low FPS (`1000 / p99.9`) | 10.0 FPS |
| Stutter count / percentage | 13 / 1.30% |
| Stutter threshold (`max(2*p50, 33.333)`) | 33.33 ms |

Additional tests assert harmonic-average math, one-second min/max buckets, a 30-second window independent of frame rate, case-insensitive PresentMon v2 parsing, optional PID/drop/display fields, separate application/display FPS, 2-second stale-stream suppression, and 5 Hz frame-history bucketing/peak preservation.

## Android performance on the physical A54

Measurements used `adb -P 5038 -s DEVICE_SERIAL shell top -b -n 6 -d 2 -p <pid>`, `dumpsys gfxinfo`, `dumpsys meminfo`, and `dumpsys battery` after a 12-second warm-up. The phone was charged over USB and displayed the live simulator stream during sampling.

| APK / optimization state | CPU, one A54 core | Rendered frames / ~21 s | `gfxinfo` janky | Frame p50 / p95 | PSS / RSS | Battery temp |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Debug, 360 ms gauges + animated bars | 59.2-77.5% | 559 | 20.75% | 19 / 40 ms | 180.9 / 313.9 MB | 21.8 C |
| Release, 360 ms gauges, bars static | 60.0-65.5% | 552 | 25.18% | 17 / 31 ms | 90.9 / 227.9 MB | 22.1 C |
| Release, 180 ms gauges, 10 Hz graph | 48.5-53.0% | 373 | 42.90% | 19 / 36 ms | 86.3 / 223.4 MB | 22.2 C |
| **Final release, 180 ms gauges, 5 Hz buckets, segment graph** | **45.0-52.0% (mean 47.6%)** | **372** | **38.44%** | **19 / 36 ms** | **94.4 / 231.5 MB** | **22.3 C** |

The final release uses about 6% of the A54's eight-core CPU capacity when expressed as aggregate CPU time (47.6% of one core / 8), cuts PSS roughly in half versus debug, renders no continuous idle animation loop, and uses 180 ms eased gauge arcs for smooth transitions. `gfxinfo` counts only frames actually submitted during sensor updates/animations, so removing long animations lowers total rendered frames while the janky **percentage** can rise because fewer settled vsync frames are in the denominator. Median render time stayed 19 ms; p95 was 36 ms.

The 60 FPS smoothness target is **not met continuously on this A54 sample**. The dashboard is event-driven, not a sustained 60 FPS loop, but animation frames are slower than a 16.7 ms deadline. A future optimization pass should move gauge animation to a dedicated draw layer or render the two dials as a single hardware-accelerated view and profile with Perfetto. No such claim is made here.

### Physical USB behavior

- Final `/health`: `mode=track-devices`, `adbPort=5038`, `targetSerials=[DEVICE_SERIAL]`, `trackerConnections=1`, `trackerRestarts=0`, `scanFailures=0`, `reverseOk=true`, `appLaunched=true`, `clients=1`.
- After the per-socket reconnect-signal fix, launching the final real-hardware server with a fresh token while the app held an old token produced one rejected old-token handshake followed by exactly **one** authenticated client connection. The live capture in `docs/images/dashboard-real-pc-a54.png` shows detected `AMD Ryzen 5 5600X` and `NVIDIA GeForce RTX 2060`, with non-elevated unavailable fields rendered as `—`.
- Process inspection during streaming showed one persistent `adb -P 5038 track-devices -l` client plus the two pre-existing ADB servers on 5037/5038. It did not spawn repeated `adb devices` commands.
- Removing `tcp:8765` from the physical device while the server ran was detected by refresh, restored automatically in **8.29 seconds** with the final 15-second refresh interval, and `clients` returned to 1 without manual action.
- An earlier identical test under the prior 30-second refresh restored in **18.11 seconds**.
- App-level latency shown in physical A54 screenshots/checks ranged from **3 to 9 ms**. This is the app ping/pong RTT over loopback+ADB, not a calibrated USB wire-level round trip with a statistical sample set.
- Interrupting the Python server terminated the persistent tracker immediately through the Windows Job Object. The pre-existing ADB servers were not restarted or stopped.

## Comparison against targets

| Target | Result | Status |
| --- | --- | --- |
| USB-first, localhost bind | Default bind `127.0.0.1`, no LAN broadcasts, reverse mapping active | Met |
| Phone works with Wi-Fi disabled | Uses loopback over `adb reverse`; no Wi-Fi APIs in connection path | Met by design and loopback tests; Wi-Fi radio was not separately toggled during capture |
| FPS telemetry 5-10 Hz | 9.01 Hz mean in simulation benchmark | Met |
| Hardware sensors 1-2 Hz | 10 status messages / 10 s simulation, 11-12 / 12 s real | Met |
| UI smooth 60 FPS | Event-driven; p50 19 ms, p95 36 ms; not sustained 60 FPS | **Not met** |
| Bounded graph history | 75-600 buckets for 15/30/60/120 s, unit-tested wrap/dedupe/merge | Met |
| No fabricated readings | `null` for unavailable/uninitialised; explicit `—` UI | Met |
| Windows <1% gaming degradation | Server aggregate CPU is small, but no controlled game A/B FPS run was completed | **Unverified** |
| Windows idle lower overhead | 0 sample callbacks at zero clients; real-hardware idle 2.53% -> below timer resolution | Met in controlled measurement |
| Automatic reconnection | Mapping loss restored in 8.29 s; WebSocket loopback backoff 0.35-2 s | Met |

## Not measured / untested

- **Controlled gaming A/B:** Forza Horizon 6 and Rainbow Six Siege are installed, but no repeatable automated in-game benchmark with identical saves/settings was run. The `<1%` gaming degradation target is therefore unverified; no claim is made from synthetic or idle measurements.
- **Second PC:** Ryzen 7 7840HS + RTX 4060 Laptop GPU was not available for live validation. Hardware names are not hardcoded; the simulator and parser fixtures cover varied hardware.
- **Multi-hour soak:** The physical session was exercised repeatedly over roughly a 30-minute development window, including reconnect and mapping-loss tests, but not a multi-hour thermal soak.
- **Android GPU utilization and SoC-zone temperature:** Non-root shell access was denied for battery sysfs, and no vendor GPU counter was read. Only battery temperature and `gfxinfo` GPU histogram/frame timing are reported.
- **Sensor calibration vs HWiNFO:** Real LHM values were inspected for plausibility, but not paired against a second hardware monitor under controlled load.
- **120 Hz mode:** The settings route can request 120 Hz, but all performance captures above used the 60 Hz preference.
- **Elevated CPU telemetry:** CPU thermal/power accuracy under Administrator elevation was not measured in the non-elevated test shell.

## Reproduce

```powershell
# Windows baseline vs candidate
cd server
..\work\.venv\Scripts\python.exe benchmark.py --baseline-dir ..\work\baseline\server `
  --scenario simulation --duration 10 --idle-duration 6 --out ..\work\benchmarks\simulation.json

..\work\.venv\Scripts\python.exe benchmark.py --baseline-dir ..\work\baseline\server `
  --scenario hardware --duration 12 --idle-duration 8 `
  --presentmon .\presentmon\PresentMon64.exe --out ..\work\benchmarks\hardware.json
```

For Android measurements, start the server for port 5038/serial `DEVICE_SERIAL`, reset `dumpsys gfxinfo`, sample `top`, and query `gfxinfo`, `meminfo`, and `battery` as described above.
