# Progress, decisions, and known limitations

## Phase status

| Phase | Status | Evidence |
| --- | --- | --- |
| 1. Repository analysis and baseline | Complete | Upstream pinned at `7d2e6c3`; entire server/protocol and Android navigation/network/settings paths inspected; baseline tests run; findings recorded in `docs/ARCHITECTURE.md` |
| 2. USB communication and connection management | Complete | Persistent `track-devices` supervisor, configurable ADB port/serial, reverse forwarding, retry/backoff, serialized commands, Windows cleanup job, Android loopback bootstrap and reconnect; exercised on `DEVICE_SERIAL` over port 5038 |
| 3. Premium Obsidian dashboard | Complete | AMOLED landscape dashboard on physical 2340x1080 A54; live gauges, frame graph, full FPS statistics, GPU/CPU details, core strip, RAM/VRAM bars, unavailable-value handling; screenshots in `docs/images/` |
| 4. Telemetry accuracy and optimization | Complete with measured limitation | PresentMon 2.x compatibility, harmonic FPS/low definitions, stutter, display cadence, stall handling, LHM generic AMD/Intel sensor matching, decoupled streams, zero-client sleep, 5 Hz bounded buckets; Android 60 FPS smoothness target not met continuously |
| 5. Customization and dedicated monitor behavior | Complete | Obsidian/Cyberpunk/Minimal, accent presets, graph duration, units, core/storage toggles, brightness/keep-awake/idle dim/pixel shift, refresh preference, separate settings route; theme switching checked on device |
| 6. Integration, benchmarks, and packaging | Complete | Backend and Android tests, real LHM/PresentMon smoke, signed release APK installed on physical A54, physical screenshots, recovery timing, Windows server benchmark, EXE build, portable bundle |

Logical commits in the final history:

1. `feat(server): add USB-first ADB supervisor and frame pipeline` - server, runtime bootstrap, scripts, backend tests, EXE build script.
2. `feat(android): build System Telemetry 2.0 instrument dashboard` - protocol/models/controller/settings/effects/dashboard/settings UI/tests/branding/release version.
3. `docs(release): add validation report, guides, screenshots, and packaging` - documentation, licences, screenshots, and final release notes.
4. `fix(android): isolate WebSocket close signals across reconnects` - per-socket completion signal prevents a late callback from an old socket closing a newly authenticated USB connection.

## Completed validation

- **Backend targeted suite:** 74 passed. Covers frame math, PresentMon parsing/stall, simulator, schema, Hub decoupling/zero-client behavior, protocol ping/pong, real LHM parser fixtures, and 12 USB supervisor tests.
- **Upstream tunnel tests:** 18 inherited failures on Windows because test shims are extensionless Python scripts passed directly to `CreateProcess` (`WinError 193`). This existed in the unmodified baseline and was left scoped out of the USB telemetry change.
- **Android unit suite:** 156 passed, 0 failed across 22 suites.
- **Android release build:** R8 shrink, lint-vital, package, zipalign, APK Signature Scheme v2/v3 verified, version 2.0.0/versionCode 20.
- **Physical device:** `DEVICE_SERIAL` verified as `SM-A546B`; release APK installed and launched automatically via `adb -P 5038 -s DEVICE_SERIAL`; `/ws` client connected through reverse loopback; dashboard and settings captured at 2340x1080.
- **Token-refresh race:** final verification started the app with a persisted stale token, then launched the real server with a fresh token. One stale handshake was rejected and the refreshed connection remained at exactly one client, with one tracker connection and zero restarts.
- **ADB:** no restarts, one persistent tracker connection, zero scan failures, one owned `track-devices` client. Existing ADB servers on ports 5037 and 5038 were not modified.
- **Cleanup:** abrupt server stop terminated the tracker through the Windows Job Object. Normal code paths remove mappings and stop PresentMon.
- **Recovery:** mapping removal restored automatically in 8.29 seconds with the final 15-second refresh; client returned to one connected session.
- **Runtime bootstrap:** official LHM and PresentMon downloads hash-verified and loaded; real RTX 2060 sensors read successfully.

## Design decisions

- **Loopback by default:** USB is a localhost socket on the phone, not a LAN listener. Wireless compatibility is explicit.
- **Existing protocol extended, not replaced:** status fields remain; compact `frame` and `pong` messages are additive. Existing Android screens/settings remain available.
- **Persistent tracker over polling:** avoids one ADB client process per second and responds to reconnects from a framed event stream.
- **Serial allowlist:** required for deterministic physical-device operation when emulators or other Android devices are attached.
- **5 Hz graph buckets:** preserves every bucket's peak while reducing graph geometry and retained samples by about half. Frame telemetry itself stays at about 10 Hz.
- **Short gauge animation, static bars:** only the requested circular gauges animate. Numeric values are never interpolated.
- **Release binary separate from source launchers:** source launchers bootstrap pinned components and expose logs; the EXE offers an optional elevated one-file deployment.

## Known limitations and follow-up work

1. **Android rendering still misses sustained 60 FPS on the tested A54.** Final release median render time is 19 ms and p95 is 36 ms. It is event-driven and visually usable, but a future pass should combine both dials into one cached draw layer or instrument with Perfetto to reduce animation-frame cost.
2. **Gaming FPS impact is unverified.** No controlled game A/B test established the `<1%` degradation target. Server CPU is low in idle/connected tests, but that is not a substitute for a repeatable in-game benchmark.
3. **Non-elevated CPU thermal/clock/power values are unavailable.** The server correctly reports dashes rather than zero. Elevated validation was not run.
4. **No second-PC live test.** Ryzen 7 7840HS + RTX 4060 Laptop configuration was unavailable.
5. **Long-duration soak and 120 Hz performance are untested.** A multi-hour run, thermal soak, and 120 Hz frame capture remain recommended before a wide release.
6. **Android GPU utilization and SoC thermal zones are not reported.** They were inaccessible through the non-root shell and are not fabricated.
7. **EXE runtime launch was not automated under UAC.** PyInstaller produced the 33.8 MB executable, while all live server measurements used the fully exercised Python entry point. The EXE intentionally carries an administrator manifest for CPU sensor access.
8. **Root/Magisk is unnecessary.** No root system component, driver modification, phone configuration change, or injected game code was added.
9. **Inherited tunnel test harness on Windows still needs portability work.** Production tunnel code remains intact; the 18 extensionless-shim test failures are a development-only issue.

## Release artifacts

- `outputs/SystemTelemetry-2.0.0.apk`
- `outputs/PcHwMonitor.exe`
- `outputs/SystemTelemetry-Windows.zip`
- `outputs/screenshots/`
- `outputs/benchmarks/`
- `outputs/signing/`
- `outputs/SHA256SUMS.txt`
