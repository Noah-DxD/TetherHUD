@echo off
REM System Telemetry - single-file Windows server build (run from project root)
setlocal
set ROOT=%~dp0
set PY=%ROOT%server\.venv\Scripts\python.exe
if not defined LHMDIR set LHMDIR=%ROOT%server\vendor
set VENDOR=%ROOT%server\vendor
set PRESENTMON=%ROOT%server\presentmon\PresentMon64.exe
if not defined CLOUDFLARED_VER set CLOUDFLARED_VER=2026.9.3

if not exist "%PY%" (
    echo Creating server\.venv and installing build dependencies...
    python -m venv "%ROOT%server\.venv"
    if errorlevel 1 exit /b 1
    "%PY%" -m pip install --disable-pip-version-check -r "%ROOT%server\requirements.txt" -r "%ROOT%server\requirements-dev.txt"
    if errorlevel 1 exit /b 1
)

if not exist "%VENDOR%\LibreHardwareMonitorLib.dll" (
    "%PY%" "%ROOT%server\bootstrap_runtime.py" --skip-presentmon
)
if not exist "%VENDOR%" mkdir "%VENDOR%"
if not exist "%PRESENTMON%" (
    "%PY%" "%ROOT%server\bootstrap_runtime.py" --skip-lhm
)

REM Embed cloudflared.exe so the optional tunnel works without a side-by-side binary.
if not exist "%VENDOR%\cloudflared.exe" (
    echo Downloading cloudflared %CLOUDFLARED_VER% into %VENDOR%...
    curl -fsSL -o "%VENDOR%\cloudflared.exe" "https://github.com/cloudflare/cloudflared/releases/download/%CLOUDFLARED_VER%/cloudflared-windows-amd64.exe"
    if errorlevel 1 (
        echo WARNING: cloudflared download failed - tunnel disabled in this build
        if exist "%VENDOR%\cloudflared.exe" del /q "%VENDOR%\cloudflared.exe"
    )
)

set PRESENTMON_ARGS=
if exist "%PRESENTMON%" set PRESENTMON_ARGS=--add-data "%ROOT%server\presentmon\PresentMon64.exe;."

"%PY%" -m PyInstaller --onefile --noconsole --uac-admin --name PcHwMonitor ^
  --hidden-import psutil --hidden-import pystray --hidden-import PIL --hidden-import pythonnet ^
  --hidden-import process_guard ^
  --add-data "%VENDOR%;." %PRESENTMON_ARGS% server\main.py
if errorlevel 1 exit /b 1
echo Built dist\PcHwMonitor.exe
endlocal
