[CmdletBinding()]
param(
    [int]$Port = 8765,
    [ValidateSet('auto', 'http', 'lib')]
    [string]$Source = 'auto',
    [switch]$Simulate,
    [switch]$WifiFallback,
    [switch]$NoLaunch,
    [switch]$NoUsb,
    [ValidateRange(250, 10000)]
    [int]$IntervalMs = 1000,
    [ValidateRange(50, 500)]
    [int]$FrameIntervalMs = 100,
    [ValidateRange(1, 65535)]
    [int]$AdbPort = 5037,
    [string[]]$AdbSerial = @(),
    [string]$Token,
    [string]$FpsProcess,
    [string]$Python,
    [string]$LhmUrl = 'http://127.0.0.1:8085/data.json',
    [switch]$SkipRuntimeDownload
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$serverDir = Join-Path $projectRoot 'server'
$venvDir = Join-Path $serverDir '.venv'
$venvPython = Join-Path $venvDir 'Scripts\python.exe'
$requirements = Join-Path $serverDir 'requirements.txt'

if (-not $Python) {
    if (Test-Path -LiteralPath $venvPython) {
        $Python = $venvPython
    } else {
        $basePython = Get-Command python -ErrorAction SilentlyContinue
        if (-not $basePython) {
            $basePython = Get-Command py -ErrorAction SilentlyContinue
        }
        if (-not $basePython) {
            throw 'Python 3.11+ was not found. Install Python or pass -Python with its full path.'
        }
        Write-Host 'Creating server\.venv and installing telemetry dependencies (first run only)...'
        & $basePython.Source -m venv $venvDir
        if ($LASTEXITCODE -ne 0) { throw 'Could not create server\.venv.' }
        $Python = $venvPython
    }
    # A previous interrupted setup can leave python.exe but no pip or packages.
    & $Python -c "import importlib.util,sys; sys.exit(int(any(importlib.util.find_spec(m) is None for m in 'fastapi uvicorn websockets psutil httpx pystray PIL qrcode pythonnet'.split())))"
    if ($LASTEXITCODE -ne 0) {
        & $Python -m ensurepip --upgrade
        if ($LASTEXITCODE -ne 0) { throw 'Could not bootstrap pip in server\.venv.' }
        & $Python -m pip install --disable-pip-version-check 'pip>=26.3.1' 'setuptools>=84.2.1'
        if ($LASTEXITCODE -ne 0) { throw 'Could not update Python packaging tools.' }
        & $Python -m pip install --disable-pip-version-check -r $requirements
        if ($LASTEXITCODE -ne 0) { throw 'Could not install server dependencies.' }
    }
}

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Python executable not found: $Python"
}

if (-not $SkipRuntimeDownload -and -not $Simulate) {
    & $Python (Join-Path $serverDir 'bootstrap_runtime.py')
    if ($LASTEXITCODE -ne 0) {
        throw 'Telemetry runtime verification failed. Check the download and hashes before starting.'
    }
}

$serverArgs = @(
    (Join-Path $serverDir 'cli.py'),
    '--port', "$Port",
    '--interval', "$IntervalMs",
    '--frame-interval', "$FrameIntervalMs",
    '--lhm-url', $LhmUrl
)
if ($Simulate) { $serverArgs += '--simulate' } else { $serverArgs += @('--source', $Source) }
if ($WifiFallback) { $serverArgs += '--wifi-fallback' }
if ($NoLaunch) { $serverArgs += '--no-launch' }
if ($NoUsb) { $serverArgs += '--no-usb' }
if (-not $NoUsb) {
    $serverArgs += @('--adb-port', "$AdbPort")
    foreach ($serial in $AdbSerial) {
        if ($serial) { $serverArgs += @('--adb-serial', $serial) }
    }
}
if ($FpsProcess) { $serverArgs += @('--fps-process', $FpsProcess) }
if ($Token) { $serverArgs += @('--token', $Token) }

Write-Host 'Starting TetherHUD (USB-first, ADB reverse managed automatically).'
Write-Host 'Leave this window open while monitoring. Press Ctrl+C to stop.'
& $Python @serverArgs
exit $LASTEXITCODE
