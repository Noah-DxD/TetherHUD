@echo off
setlocal
cd /d "%~dp0"
set "PY=server\.venv\Scripts\python.exe"
if not exist "%PY%" (
    python -m venv server\.venv
    if errorlevel 1 exit /b 1
)
"%PY%" -m ensurepip --upgrade
if errorlevel 1 exit /b 1
"%PY%" -m pip install --disable-pip-version-check "pip>=26.3.1" "setuptools>=84.2.1"
if errorlevel 1 exit /b 1
"%PY%" -m pip install --disable-pip-version-check -r server\requirements-dev.txt
if errorlevel 1 exit /b 1
"%PY%" server\bootstrap_runtime.py
if errorlevel 1 exit /b 1
REM Only include verified DLLs and PresentMon. Optional cloudflared stays external.
"%PY%" -m PyInstaller --onefile --noconsole --uac-admin --name TetherHUD ^
  --hidden-import psutil --hidden-import pystray --hidden-import PIL --hidden-import pythonnet ^
  --hidden-import process_guard --icon server\app_icon.ico ^
  --add-data "server\vendor\lhm-0.9.6;." ^
  --add-data "server\presentmon\PresentMon64.exe;." server\main.py
if errorlevel 1 exit /b 1
echo Built dist\TetherHUD.exe
endlocal
