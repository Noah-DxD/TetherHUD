# Changelog

## 2.0.0 - 2026-12-18

### Added

- USB-first Windows telemetry supervisor with persistent `adb track-devices -l`, configurable `-P` ADB server port, serial allowlist, 15-second reverse-mapping refresh, capped retries, serialized commands, cleanup, and Windows kill-on-close Job Object.
- Protocol v2: separate 1 Hz `status` and 100 ms target `frame` streams, `welcome` capabilities, and application-level `ping`/`pong` latency measurement.
- Complete frame statistics: current, harmonic average, min/max, 1% low, 0.1% low, p50/p95/p99/p99.9 frame times, stutter percentage/count/threshold, separate displayed FPS, graph sample average/peak, and sample cursor.
- PresentMon 2.x capitalized CSV header support, dedicated `PcHwMonitorTelemetry` ETW session, stale-session recovery, and 2-second stall suppression.
- Obsidian, Cyberpunk, and Minimal instrument themes with custom GPU/CPU accent presets.
- Full-screen landscape dashboard for the Galaxy A54: status/latency/game header, large current FPS, stat blocks, 5 Hz-bucketed frame-time spike graph, animated GPU/CPU gauges, sensor details, core-load strip, RAM/VRAM bars, and optional storage/network readout.
- Managed `USB Direct` Android server profile, loopback plaintext exemption, token bootstrap intent, 350 ms-2 s localhost reconnect backoff, and latency flow.
- Separate instrument settings route for brightness, keep-awake, idle dimming, AMOLED pixel shift, 60/120 Hz preference, graph duration 15/30/60/120 s, temperature unit, theme, accents, and optional panels.
- Windows launchers, sign-in task installer, pinned runtime bootstrap, single-file EXE build script, Python benchmark harness, signed release APK, screenshots, architecture, install, benchmark, and progress documents.

### Changed

- Windows server now binds `127.0.0.1` by default and disables UDP discovery. Wi-Fi/tunnel compatibility requires explicit `--wifi-fallback`.
- `Hub` no longer performs any sampling while no client is connected.
- LibreHardwareMonitor is constructed once for auto source; AMD Tctl/Tdie, package power, and `Core #N` clocks are detected generically; uninitialized zero/negative thermal, clock, and power readings become unavailable.
- Android page title/label is now **System Telemetry** in all bundled locales; version is `2.0.0` (versionCode 20). Existing package ID and legacy features remain.
- App requests fixed sensor landscape, immersive system bars, hardware acceleration, and single-top activity delivery.

### Fixed

- PresentMon 2.6.1 produced no frames with the upstream lowercase-only parser.
- Idle Windows telemetry no longer continuously polls hardware with zero clients.
- ADB supervision no longer spawns a device-list process every second or overlaps stop cleanup with an in-flight scan.
- Orphaned tracker/PresentMon children are terminated when the Windows server process exits abruptly.
- Dashboard text no longer inherits Material body line height inside compact instrument panels, fixing clipping at 450 dpi.
- Frame graph replaces one-segment-per-sample calls with bucketed histories and renders spikes reliably on the physical A54.
- A late close/failure callback from a superseded WebSocket can no longer terminate the newly authenticated connection or open a duplicate client after a token refresh.

### Validation

- 74 targeted backend tests pass, including 12 USB supervisor tests; 18 inherited Windows tunnel-shim tests remain the upstream harness limitation.
- Android unit suite passes (156 tests at final release).
- Installed and exercised on `DEVICE_SERIAL` (`SM-A546B`, Android 15) over isolated ADB port 5038.
- Mapping-loss recovery measured at 18.11 seconds under the prior 30-second refresh; default is now 15 seconds.
- Detailed measured results and untested items are recorded in `docs/BENCHMARKS.md` and `docs/PROGRESS.md`.
