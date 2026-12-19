# Changelog

## 1.0.1 — 2026-12-19

- Select a stable foreground rendering process and swap chain. Keep manual targeting in the EXE and add it to the PowerShell launcher.
- Keep frame updates independent of slow sensor reads. Stop idle capture and clear stale frame, display and sensor values.
- Recover ADB transport changes and interrupted Python setup. Require explicit selection for network ADB and emulators.
- Fix WebSocket authentication, retry timing, credential handling, health response privacy and Android backup exclusions.
- Adapt the dashboard to usable screen bounds, keep units on one line and reset the chart when the renderer changes.
- Move to LibreHardwareMonitor 0.9.6. Verify individual runtime DLLs and PresentMon. Optional cloudflared is no longer downloaded by the build.

Existing TetherHUD installations can upgrade in place with a matching signing key. See the [audit and test notes](docs/AUDIT.md) for limitations.

## 1.0.0

First public TetherHUD release, derived from Xeakaes/PcHWmonitor. Added the USB dashboard, ADB supervision and a dedicated frame telemetry stream.
