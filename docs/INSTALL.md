# Installation and build guide

## 1. Windows server

### Prerequisites

- Windows 10 or 11, Python 3.11 or newer.
- Android SDK platform-tools (`adb.exe`). `server/adb_reverse.py` searches `PATH`, `ANDROID_HOME`, `ANDROID_SDK_ROOT`, `%LOCALAPPDATA%\Android\Sdk`, and `%USERPROFILE%\Android\Sdk`.
- An Android device with USB debugging authorized. The Windows supervisor does not change drivers or phone settings.
- An existing ADB server. The supervisor never calls `start-server`, `kill-server`, or restarts ADB.

### One-command launch

From the repository root in PowerShell:

```powershell
# Development PC with isolated ADB server 5038 and one physical A54
.\scripts\Start-UsbTelemetry.ps1 -AdbPort 5038 -AdbSerial DEVICE_SERIAL

# Standard single-ADB-server setup (port 5037, all authorized devices)
.\scripts\Start-UsbTelemetry.cmd

# Same as the first command
.\scripts\Start-UsbTelemetry-A54.cmd
```

The PowerShell launcher creates `server\.venv` when needed, installs `server\requirements.txt`, runs `server\bootstrap_runtime.py`, and then starts `server\cli.py`. Bootstrap downloads these official pinned artifacts into ignored runtime folders:

| Component | Version | Location | SHA-256 |
| --- | --- | --- | --- |
| LibreHardwareMonitor (.NET Framework 4.7.2) | v0.9.4 | `server\vendor\` | `d2e397cc4d33d65c6493dff83b9335bc341a3af31caafceef83f717fdab748` (archive) |
| PresentMon x64 | v2.6.1 | `server\presentmon\PresentMon64.exe` | `809c339627136cb618b1c702a330045614d90bed42a9a4c74f0d817d8142845a` |

If the computer is offline after the runtime has been downloaded once, pass `-SkipRuntimeDownload`. If the initial download fails, the server still starts; affected sensors remain explicitly unavailable.

### Elevation and CPU thermal sensors

LibreHardwareMonitor needs elevated access for several CPU sensors. Run the launcher from an Administrator PowerShell to expose CPU package/Tctl temperature, effective clock, and package power. A normal-user server rejects uninitialized `0` readings and reports them as `null`/`—`; GPU sensors, GPU clocks/power/hotspot, usage, RAM, fans, and available CPU loads work without elevation.

### USB-only and Wi-Fi fallback

Default mode:

```text
Bind:      127.0.0.1:8765
Discovery: disabled
ADB:       adb -P <adb-port> track-devices -l
Reverse:   adb -P <adb-port> -s <serial> reverse tcp:8765 tcp:8765
```

Wi-Fi/tunnel compatibility is opt-in:

```powershell
.\scripts\Start-UsbTelemetry.ps1 -WifiFallback
```

With `-WifiFallback`, the server binds `0.0.0.0`, enables the upstream UDP discovery broadcaster, and still supervises USB unless `-NoUsb` is also passed. Remote plaintext connections still require token auth and in-app consent.

### Other launcher switches

```powershell
.\scripts\Start-UsbTelemetry.ps1 -Simulate                 # deterministic demo telemetry
.\scripts\Start-UsbTelemetry.ps1 -Source lib             # embedded/home LHM library
.\scripts\Start-UsbTelemetry.ps1 -Source http            # external LHM web server
.\scripts\Start-UsbTelemetry.ps1 -NoLaunch               # reverse only; do not launch APK
.\scripts\Start-UsbTelemetry.ps1 -FrameIntervalMs 100 -IntervalMs 1000
.\scripts\Start-UsbTelemetry.ps1 -Token 'fixed-token'    # otherwise random per run
```

### Start at sign-in

```powershell
# Run from an elevated PowerShell if Windows requires it for root task creation
.\scripts\Install-AutoStart.ps1 -AdbPort 5038 -AdbSerial DEVICE_SERIAL -DelaySeconds 10

# Remove
.\scripts\Install-AutoStart.ps1 -Uninstall
```

The scheduled task starts the same hidden PowerShell launcher after sign-in, allows battery operation, does not stop on battery, and has a one-minute restart interval. Re-run the launcher directly to watch logs while troubleshooting.

### Single-file EXE

```powershell
.\build_exe.bat
# Result: dist\PcHwMonitor.exe
```

`build_exe.bat` creates a local server virtual environment, runs the pinned bootstrap, optionally bundles `cloudflared.exe`, and invokes PyInstaller with LibreHardwareMonitor and PresentMon. Command-line options such as `--adb-port 5038 --adb-serial DEVICE_SERIAL` are supported by the EXE through the same `cli.py` entry point.

## 2. Android APK

### Install the release deliverable

Verify the serial/model before installing. The test phone is `DEVICE_SERIAL`, model `SM-A546B`.

```powershell
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
$serial = 'DEVICE_SERIAL'
$model = (& $adb -P 5038 -s $serial shell getprop ro.product.model).Trim()
if ($model -ne 'SM-A546B') { throw "Unexpected model: $model" }
& $adb -P 5038 -s $serial install -r .\outputs\SystemTelemetry-2.0.0.apk
```

The server launch intent supplies the current token, selects the `USB Direct` profile, and opens the dashboard. If the user starts the app manually without that intent, use **Link settings / Add server** and enter `127.0.0.1`, port `8765`, and the token printed by the server.

### Build from source

Requirements: JDK 21+ (the repository wrapper uses Gradle 9.7), Android SDK platform/build-tools matching `compileSdk 37`, and an Android SDK path.

```powershell
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME

.\gradlew.bat :app:testDebugUnitTest :app:assembleDebug
$adb = "$env:ANDROID_HOME\platform-tools\adb.exe"
& $adb -P 5038 -s DEVICE_SERIAL install -r .\app\build\outputs\apk\debug\app-debug.apk
```

Release build:

```powershell
.\gradlew.bat :app:assembleRelease
$bt = "$env:ANDROID_HOME\build-tools\36.0.0"
& "$bt\zipalign.exe" -p -f 4 .\app\build\outputs\apk\release\app-release-unsigned.apk .\outputs\SystemTelemetry-aligned.apk
& "$bt\apksigner.bat" sign --ks .\outputs\signing\pc-telemetry-release.jks `
  --ks-pass pass:TelemetryA54-2026! --key-pass pass:TelemetryA54-2026! `
  --ks-key-alias systemtelemetry `
  --out .\outputs\SystemTelemetry-2.0.0.apk .\outputs\SystemTelemetry-aligned.apk
& "$bt\apksigner.bat" verify --verbose .\outputs\SystemTelemetry-2.0.0.apk
```

The deliverable APK is signed with the project-local release key delivered in `outputs/signing/`. Keep that key private if publishing beyond personal sideloading, or replace it with your own Play/enterprise key and signing configuration.

## 3. Phone setup and behavior

1. Keep USB debugging authorized for this computer and the existing ADB server on its chosen port (5038 on the current development PC).
2. Start the Windows launcher for that port and serial.
3. The supervisor waits for the device state `device`, installs reverse forwarding, and launches `com.Obscrum.pchwmonitor/.MainActivity` with USB bootstrap extras.
4. The app requests fixed landscape, hides system bars and navigation, keeps the screen awake, applies the configured brightness, and connects to `ws://127.0.0.1:8765/ws`.
5. On USB loss, the server notices via the persistent tracker. On replug/re-authorization it reapplies the mapping and sends a new launch intent so the current token replaces any stale token. If only the reverse mapping disappears, the 15-second refresh restores it and the app reconnects automatically.

The phone does not need root for this flow. Root and Magisk are not required and were not used. Battery protection settings remain under Android/Samsung control; the app only sets a window brightness override and keep-awake flag while its activity is alive.

## 4. Troubleshooting

### ADB port conflicts or protocol faults

Keep separate ADB servers on distinct ports and consistently use `-P`:

```powershell
& $adb -P 5038 devices -l
& $adb -P 5038 -s DEVICE_SERIAL get-state
& $adb -P 5038 -s DEVICE_SERIAL reverse --list
```

Do not point the server at a faulty port. Start/stop only the ADB server you own, then pass the working port to `-AdbPort` / `--adb-port`. The telemetry supervisor itself never restarts ADB.

### Emulator is ignored

Pass `--adb-serial DEVICE_SERIAL` (or `-AdbSerial DEVICE_SERIAL`). The serial allowlist is applied before mapping, launch, health, or failure logging; other transports do not appear in telemetry health.

### No FPS stream

1. Confirm `server/presentmon/PresentMon64.exe` exists and matches the pinned hash.
2. Start a presenting application. The dashboard intentionally shows `NO ACTIVE GAME` rather than inventing FPS when PresentMon sees no frames.
3. To target a specific process, pass `--fps-process game.exe` to `server/cli.py` or `server/main.py`.
4. If an old capture was force-killed, the new process reclaims `PcHwMonitorTelemetry` with `--stop_existing_session` and `--terminate_existing_session` is available through `PresentMon64.exe`.

### CPU readings show dashes

Run elevated. Values of zero or NaN from an inaccessible sensor are deliberately mapped to unavailable, not displayed as 0 °C or 0 W.

### Server health

```powershell
Invoke-RestMethod http://127.0.0.1:8765/health | ConvertTo-Json -Depth 8
```

Expected USB fields include `mode: track-devices`, `adbPort`, `targetSerials`, `trackerRunning`, `trackerConnections`, `trackerRestarts`, `scanFailures`, `reverseOk`, `appLaunched`, and per-device retry counters.

### Tests

```powershell
cd server
..\work\.venv\Scripts\python.exe -m pytest tests\test_usb.py tests\test_frame_stats_ext.py tests\test_main.py `
  tests\test_hub.py tests\test_fps.py tests\test_lhm.py tests\test_lhm_lib.py `
  tests\test_lhm_v2.py tests\test_schema.py tests\test_simulator.py tests\test_system.py -q
```

The upstream `test_tunnel.py` spawns extensionless Python shims directly; all 18 failures on this Windows host are the inherited `WinError 193` harness issue and do not involve the new server path. See `docs/PROGRESS.md`.
