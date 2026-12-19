# PresentMon capture

From the repository root, run `python server/bootstrap_runtime.py --skip-lhm` to install the pinned [PresentMon 2.6.1 x64 console](https://github.com/GameTechDev/PresentMon/releases/tag/v2.6.1). The bootstrap verifies SHA-256. The executable is ignored by Git and bundled by `build_exe.bat`. Keep the [MIT notice](../../licenses/PresentMon.txt) with redistributed builds.

With a connected client the server reads PresentMon CSV from stdout. Use `--fps-process game.exe` to restrict the renderer. The server stops its named ETW session after three idle seconds and at graceful shutdown. A forced kill can leave an orphaned session. A subsequent launch on the same telemetry port asks PresentMon to replace it.

If no frame data appears, try this from the repository root in an elevated PowerShell window while a game is rendering.

```powershell
.\server\presentmon\PresentMon64.exe --session_name TetherHUDCheck --process_name game.exe --output_stdout --no_console_stats --timed 15 --terminate_after_timed
```

Replace `game.exe` with the actual renderer name. Empty output, missing intervals and ETW loss warnings limit what can be measured. A sensor reading alone does not confirm that frame capture is working. See [measurement definitions](../../docs/AUDIT.md#frame-measurement).
