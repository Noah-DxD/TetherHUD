[CmdletBinding()]
param(
    [string]$TaskName = 'PC Instrument Telemetry',
    [int]$DelaySeconds = 10,
    [int]$Port = 8765,
    [int]$AdbPort = 5037,
    [string[]]$AdbSerial = @(),
    [switch]$WifiFallback,
    [switch]$Simulate,
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction Stop
    Write-Host "Removed scheduled task '$TaskName'."
    exit 0
}

$launcher = (Resolve-Path (Join-Path $PSScriptRoot 'Start-UsbTelemetry.ps1')).Path
$arguments = @(
    '-NoProfile',
    '-WindowStyle', 'Hidden',
    '-ExecutionPolicy', 'Bypass',
    '-File', "`"$launcher`"",
    '-Port', "$Port",
    '-AdbPort', "$AdbPort"
)
foreach ($serial in $AdbSerial) {
    if ($serial) { $arguments += @('-AdbSerial', $serial) }
}
if ($WifiFallback) { $arguments += '-WifiFallback' }
if ($Simulate) { $arguments += '-Simulate' }
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ($arguments -join ' ')
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$trigger.Delay = "PT${DelaySeconds}S"
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description 'Starts the USB-first PC telemetry server after sign-in and supervises ADB reverse forwarding.' `
    -Force | Out-Null

Write-Host "Installed scheduled task '$TaskName'. It starts hidden at sign-in after ${DelaySeconds}s."
Write-Host "Remove it with: .\scripts\Install-AutoStart.ps1 -Uninstall"
