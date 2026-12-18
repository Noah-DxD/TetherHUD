# TetherHUD

Turn an Android phone into a landscape dashboard for your Windows PC. TetherHUD sends hardware readings and frame timings over USB. Your phone draws the gauges and graphs, leaving the game screen clear.

[Download v1.0.0](https://github.com/Noah-DxD/TetherHUD/releases/tag/v1.0.0) · [Installation](#installation) · [USB setup](#usb-setup)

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

1. Download **TetherHUD-1.0.0.apk**, **TetherHUD-1.0.0.exe** and **SHA256SUMS.txt** from the [release](https://github.com/Noah-DxD/TetherHUD/releases/tag/v1.0.0).
2. In PowerShell, run `Get-FileHash .\TetherHUD-1.0.0.* -Algorithm SHA256` in the download folder. Compare both hashes with the checksum file.
3. Download [Android SDK Platform-Tools for Windows](https://developer.android.com/tools/releases/platform-tools). Extract the archive and add the folder containing `adb.exe` to your Windows PATH. Open a new PowerShell window and run `adb version`.
4. Copy the APK to your phone and open it to install. Alternatively, install it from PowerShell after authorizing USB debugging below with `adb install -r .\TetherHUD-1.0.0.apk`.

## USB setup

1. On Android, open **Settings → About phone** and tap **Build number** seven times. On Samsung phones, look under **Software information**.
2. Enable **USB debugging** in **Developer options**. Connect the phone and approve the debugging prompt only on a PC you trust.
3. Run `adb devices`. The phone should appear with the status `device`. If it says `unauthorized`, unlock the phone and accept the prompt.
4. Run **TetherHUD-1.0.0.exe** and approve the Windows administrator prompt for hardware sensor access. The executable runs in the system tray and includes the Python runtime.
5. The server forwards port 8765 over USB, opens TetherHUD and supplies a session token automatically. Look for **USB LINK**. Start a game to populate the frame graph.

The server targets all authorized devices by default. To select one, run `.\TetherHUD-1.0.0.exe --adb-serial SERIAL`, replacing `SERIAL` with the identifier from `adb devices`. Use **Exit** in the tray menu to stop the server.

### Troubleshooting

| Symptom | What to check |
| --- | --- |
| Phone missing from ADB | Try a data cable, another USB port or the phone manufacturer's Windows USB driver. |
| Dashboard disconnected | Check that the server is running and `adb reverse --list` shows `tcp:8765`. Reconnect the phone. |
| A reading shows — | The sensor may be unavailable on this hardware. Check that the server has administrator access. |
| No active game | PresentMon has no active frame source. Hardware readings continue independently. |

## Building from source

- **Android** — Install JDK 17 or later and Android SDK 37. Set `ANDROID_HOME` and run `.\gradlew.bat :app:assembleRelease`. For signing, supply a private root-level `key.properties` with `storeFile`, `storePassword`, `keyAlias` and `keyPassword`. Without it the release APK is unsigned.
- **Windows** — Install Python 3.11 and run `.\build_exe.bat` from the repository root. The build downloads runtime dependencies and writes `dist\TetherHUD.exe`. The published build omits the optional cloudflared executable.
- **Development** — Run `.\scripts\Start-UsbTelemetry.cmd -Simulate` to preview the dashboard without a game.

## License and credits

TetherHUD is a fork of [Xeakaes/PcHWmonitor](https://github.com/Xeakaes/PcHWmonitor) at [7d2e6c3](https://github.com/Xeakaes/PcHWmonitor/commit/7d2e6c3bd88a796e16fd9eb2b0fdc94200c413e9). The original authors and contributors retain credit for their work. This fork adds the USB connection manager, landscape instrument dashboard and frame telemetry pipeline.

TetherHUD is distributed under the [GNU Affero General Public License v3.0](LICENSE). See [third-party notices](licenses/NOTICE.md) for hardware monitoring, frame capture, fonts and other dependencies.
