# TetherHUD

Turn an Android phone into a landscape dashboard for your Windows PC. TetherHUD sends hardware readings and frame timings over USB. Your phone draws the gauges and graphs, leaving the game screen clear.

[Installation](#installation) · [USB setup](#usb-setup) · [Frame statistics](docs/AUDIT.md#frame-measurement) · [Changelog](CHANGELOG.md)

**Release status** — Main contains the unreleased 1.0.1 candidate. The [published 1.0.0 release](https://github.com/Noah-DxD/TetherHUD/releases/tag/v1.0.0) bundles an older hardware library affected by [Microsoft's WinRing0 advisory](https://support.microsoft.com/en-us/windows/security/threat-malware-protection/microsoft-defender-antivirus-alert-vulnerabledriver-winnt-winring0). Keep Windows security protections enabled. Use the updated source build below for the Windows server while the candidate is under review.

![TetherHUD showing GPU and CPU gauges, FPS, frame times and memory usage](docs/images/dashboard.png)

*Galaxy A54 running the release APK with simulated game data.*

## Features

- Track CPU and GPU load, clocks, temperatures and power alongside per-core activity, RAM and VRAM.
- Compare current and average FPS with 1% and 0.1% lows. Use the frame-time graph to spot uneven pacing.
- Receive hardware readings once per second and frame updates about ten times per second. The server pauses sensor polling when no client is connected.
- Reconnect automatically over USB. The default server listens on localhost and requires no Wi-Fi.
- Choose Obsidian, Cyberpunk or Minimal, adjust brightness and graph history, and enable idle dimming or AMOLED pixel shifting.

![Instrument settings for themes, colors, graph history, brightness and refresh rate](docs/images/settings.png)

## Installation

You need Windows 10 or 11 (x64), Android 7.0 or later and a USB data cable.

1. For the existing Android release, download **TetherHUD-1.0.0.apk** and **SHA256SUMS.txt** from the [release](https://github.com/Noah-DxD/TetherHUD/releases/tag/v1.0.0). The Android app also works with the updated Windows server.
2. In PowerShell, run `Get-FileHash .\TetherHUD-1.0.0.apk -Algorithm SHA256` in the download folder. Compare the hash with the checksum file.
3. Download [Android SDK Platform-Tools for Windows](https://developer.android.com/tools/releases/platform-tools). Extract the archive and add the folder containing `adb.exe` to your Windows PATH. Open a new PowerShell window and run `adb version`.
4. Copy the APK to your phone and open it to install. Alternatively, install it from PowerShell after authorizing USB debugging below with `adb install -r .\TetherHUD-1.0.0.apk`.

## USB setup

1. On Android, open **Settings → About phone** and tap **Build number** seven times. On Samsung phones, look under **Software information**.
2. Enable **USB debugging** in **Developer options**. Connect the phone and approve the debugging prompt only on a PC you trust.
3. Run `adb devices`. The phone should appear with the status `device`. If it says `unauthorized`, unlock the phone and accept the prompt.
4. From a checkout of this repository, install Python 3.11 and run `.\scripts\Start-UsbTelemetry.cmd` in PowerShell. Alternatively, run the [locally built executable](#building-from-source) and approve the Windows prompt. The executable runs in the system tray and includes Python. The launcher needs internet for its initial downloads. Once dependencies are installed, USB monitoring requires no internet, Wi-Fi or Android root.
5. The server forwards port 8765 over USB, opens TetherHUD and supplies a session token automatically. Look for **USB LINK**. Start a game to populate the frame graph.

The candidate targets authorized USB phones by default. Conventional emulator and wireless ADB identifiers require explicit selection. Use **Exit** in the tray menu or Ctrl+C in the script window to stop the server. Run only one server per telemetry port.

| Purpose | Windows executable | Source launcher |
| --- | --- | --- |
| Use an ADB daemon on 5038 | `--adb-port 5038` | `-AdbPort 5038` |
| Select a phone or emulator | `--adb-serial SERIAL` | `-AdbSerial SERIAL` |
| Target a specific renderer | `--fps-process game.exe` | `-FpsProcess game.exe` |

Use the serial shown by `adb -P 5038 devices` if that is your ADB port. Repeat `--adb-serial` to select multiple devices. To target Siege on a PC with a separate ADB server, run the following command from the project directory.

```powershell
.\scripts\Start-UsbTelemetry.cmd -AdbPort 5038 -FpsProcess RainbowSix.exe
```

### Troubleshooting

| Symptom | What to check |
| --- | --- |
| Phone missing from ADB | Try a data cable, another USB port or the phone manufacturer's Windows USB driver. |
| Dashboard disconnected | Check that the server is running and `adb reverse --list` shows `tcp:8765`. If using port 5038, run `adb -P 5038 reverse --list`. Reconnect the phone. |
| A reading shows — | The sensor may be unavailable. Some low-level sensors require administrator access and a compatible PawnIO installation. TetherHUD does not install a driver. |
| No active game | Check the game is rendering and the correct process is selected. If PresentMon itself returns no CSV rows, a process override cannot recover them. Hardware readings continue independently. |

## Building from source

- **Android** — Install JDK 17 or later and Android SDK 37. Set `ANDROID_HOME` and run `.\gradlew.bat :app:assembleRelease`. For signing, supply a private root-level `key.properties` with `storeFile`, `storePassword`, `keyAlias` and `keyPassword`. Without it the release APK is unsigned.
- **Windows** — Install Python 3.11 and run `.\build_exe.bat` from the repository root. It verifies the sensor and frame runtimes, then writes `dist\TetherHUD.exe`. Optional cloudflared is external.
- **Development** — Run `.\scripts\Start-UsbTelemetry.cmd -Simulate` to preview the dashboard without a game.

## License and credits

TetherHUD is a fork of [Xeakaes/PcHWmonitor](https://github.com/Xeakaes/PcHWmonitor) at [7d2e6c3](https://github.com/Xeakaes/PcHWmonitor/commit/7d2e6c3bd88a796e16fd9eb2b0fdc94200c413e9). The original authors and contributors retain credit for their work. This fork adds the USB connection manager, landscape instrument dashboard and frame telemetry pipeline.

TetherHUD is distributed under the [GNU Affero General Public License v3.0](LICENSE). See [third-party notices](licenses/NOTICE.md) for hardware monitoring, frame capture, fonts and other dependencies.
