@echo off
setlocal
REM Current development PC: isolated ADB server on 5038, target Galaxy A54 only.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-UsbTelemetry.ps1" -AdbPort 5038 -AdbSerial DEVICE_SERIAL %*
exit /b %ERRORLEVEL%
