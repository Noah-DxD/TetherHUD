@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-UsbTelemetry.ps1" %*
exit /b %ERRORLEVEL%
