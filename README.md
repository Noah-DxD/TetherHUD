# System Telemetry 2.0

**A USB-first Android instrument cluster for live PC hardware and frame telemetry.**

System Telemetry is a fork of [Xeakaes/PcHWmonitor](https://github.com/Xeakaes/PcHWmonitor) at commit `7d2e6c3` (v1.6.4). It turns an Android phone into a dedicated landscape performance display connected over USB, without video streaming, injected game code, or a PC-side renderer.

![System Telemetry on Galaxy A54](docs/images/dashboard-obsidian-a54.png)

Live physical-A54 capture against this PC with `--source auto` (non-elevated, so unavailable CPU thermal/clock/power fields are shown as `—` and no active presenting application shows `NO ACTIVE GAME`):

![Live Ryzen 5 5600X and RTX 2060 telemetry on Galaxy A54](docs/images/dashboard-real-pc-a54.png)

## What changed

- **USB transport is the default.** The Windows server binds to `127.0.0.1:8765`; a supervisor keeps `adb reverse tcp:8765 tcp:8765` installed for selected devices. Wi-Fi and UDP discovery require `--wifi-fallback`.
- **Low-overhead ADB supervision.** One persistent `adb -P <port> track-devices -l` stream replaces second-by-second `adb devices` processes. Short commands are serialized, timeout-bounded, and retried with capped exponential backoff. On Windows, a Job Object guarantees that the tracker dies with the server.
- **Configurable ADB endpoint and targets.** Use `--adb-port` / `-AdbPort` and repeatable `--adb-serial` / `-AdbSerial`. Omitting serial filters supervises every authorized device.
- **Decoupled telemetry.** Slow hardware samples travel at 1 Hz. Compact `frame` messages travel independently at about 10 Hz. The server does not poll sensors when no client is connected.
- **PresentMon 2.x verified.** The upstream parser expected `msBetweenPresents`, while PresentMon 2.x emits `MsBetweenPresents`; the original captured no frames on PresentMon 2.6.1. The new parser accepts both schemas and uses a dedicated `PcHwMonitorTelemetry` ETW session.
- **Complete frame statistics.** Current, harmonic-average, per-second min/max, 1% low, 0.1% low, frame-time percentiles, stutter percentage, and optional displayed FPS are computed in [`server/adapters/fps.py`](server/adapters/fps.py). Exact definitions are in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
- **Obsidian instrument dashboard.** AMOLED black, `#111923` panels, mint `#51E8B3` GPU/FPS accents, ice-blue `#66B7FF` CPU accents, Sora and JetBrains Mono typography, animated circular gauges, a 5 Hz-bucketed frame-time graph, core loads, and RAM/VRAM bars.
- **Dedicated monitor controls.** Immersive landscape mode, keep-awake, configurable brightness, idle dimming, subtle AMOLED pixel shifting, 60/120 Hz preference, Celsius/Fahrenheit, graph history, accent overrides, and three themes: Obsidian, Cyberpunk, and Minimal.
- **Android reconnection.** The managed `USB Direct` profile connects to loopback, retries every 0.35-2 seconds after disconnects, and receives each new server token through an ADB launch intent.

## Quick start on Windows

Requirements: Windows 10/11, Python 3.11+, authorized Android USB debugging, and Android platform-tools.

From PowerShell in the repository root:

```powershell
# Current development PC: isolated ADB server on 5038, only the Galaxy A54
.\scripts\Start-UsbTelemetry.ps1 -AdbPort 5038 -AdbSerial DEVICE_SERIAL

# Standard setup: ADB server on 5037, every authorized device
.\scripts\Start-UsbTelemetry.cmd

# Convenience launcher using the same current-PC settings
.\scripts\Start-UsbTelemetry-A54.cmd
```

On first run the launcher creates `server/.venv`, installs the declared Python requirements, downloads pinned official LibreHardwareMonitor v0.9.4 (.NET Framework 4.7.2) and PresentMon v2.6.1 binaries with SHA-256 verification, applies reverse forwarding, and launches the Android activity with `pchw_usb=true`, the port, and the per-run token.

Run PowerShell as Administrator for CPU package temperature, effective clock, and package power. Without elevation, LibreHardwareMonitor returns zero/uninitialized values; the server converts those to `null` and the UI displays `—` instead of inventing readings.

To start at sign-in:

```powershell
.\scripts\Install-AutoStart.ps1 -AdbPort 5038 -AdbSerial DEVICE_SERIAL
# Remove later with:
.\scripts\Install-AutoStart.ps1 -Uninstall
```

### Common server options

```text
--host 127.0.0.1          Default USB-only bind address
--wifi-fallback           Bind 0.0.0.0 and enable LAN discovery
--port 8765               Telemetry/ADB-reverse port
--adb-port 5037           Existing ADB server port (or ANDROID_ADB_SERVER_PORT)
--adb-serial SERIAL       Target a specific device; repeat for multiple devices
--interval 1000           Hardware status interval in ms
--frame-interval 100      Frame telemetry interval in ms
--reverse-refresh 15      Mapping refresh interval in seconds
--no-usb                  Disable ADB supervision
--simulate                Deterministic demo telemetry
--token VALUE             Fixed access token; otherwise generated per run
```

## Install or build Android

Prebuilt deliverables are under [`outputs/`](outputs/):

- `SystemTelemetry-2.0.0.apk` - signed, R8-optimized release APK (versionCode 20)
- `PcHwMonitor.exe` - optional single-file Windows server build
- `SystemTelemetry-Windows.zip` - portable Windows source/runtime launcher bundle
- `benchmarks/` and `screenshots/` - measured results and physical A54 captures

Manual install on the verified A54 over ADB port 5038:

```powershell
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
& $adb -P 5038 -s DEVICE_SERIAL install -r .\outputs\SystemTelemetry-2.0.0.apk
```

Build and test from source:

```powershell
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
.\gradlew.bat :app:testDebugUnitTest :app:assembleDebug
```

Full build, signing, installation, and troubleshooting details are in [`docs/INSTALL.md`](docs/INSTALL.md).

## Protocol

The authenticated WebSocket endpoint remains `ws://127.0.0.1:8765/ws`.

| Message | Direction | Rate | Purpose |
| --- | --- | --- | --- |
| `welcome` | server to client | connect | `intervalMs`, `frameIntervalMs`, `protocolVersion: 2`, source |
| `status` | server to client | 1 Hz default | Full hardware snapshot plus a compatibility FPS snapshot |
| `frame` | server to client | 100 ms target | Current and rolling frame statistics, display cadence, sample cursor |
| `ping` / `pong` | client/server | 2 s app heartbeat | Echoed ID used for round-trip latency |

Existing token authentication, browser-Origin rejection, TLS/WSS, self-signed certificate pinning, Cloudflare tunnel support, multi-PC server management, history, and QR setup remain in the codebase. Plaintext remote connections still require explicit consent; loopback USB connections do not.

## Documentation

- [Architecture, repository analysis, and statistical definitions](docs/ARCHITECTURE.md)
- [Installation and build guide](docs/INSTALL.md)
- [Measured benchmarks and validation](docs/BENCHMARKS.md)
- [Phase progress and known limitations](docs/PROGRESS.md)
- [Changelog](CHANGELOG.md)

## License and attribution

The inherited project is AGPL-3.0. LibreHardwareMonitor is AGPL-3.0; PresentMon is MIT. Sora and JetBrains Mono are bundled under the SIL Open Font License in [`licenses/`](licenses/). The runtime binaries are downloaded and hash-verified rather than committed.
