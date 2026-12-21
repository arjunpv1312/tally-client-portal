$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$launcher = Join-Path $repoRoot "run_sync_silent.vbs"
if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) {
    throw "Silent sync launcher not found: $launcher"
}

$currentUser = [Security.Principal.WindowsIdentity]::GetCurrent().Name
if (-not $currentUser) {
    throw "Unable to determine the current Windows user."
}

$action = New-ScheduledTaskAction `
    -Execute (Join-Path $env:SystemRoot "System32\wscript.exe") `
    -Argument "//B //NoLogo `"$launcher`"" `
    -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $currentUser
$principal = New-ScheduledTaskPrincipal `
    -UserId $currentUser `
    -LogonType Interactive `
    -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero)

Register-ScheduledTask `
    -TaskName "TallySync Silent Tally Sync" `
    -Description "Starts the hidden TallySync TallyPrime sync daemon at the current user's logon." `
    -Action $action `
    -Trigger $trigger `
    -Principal $principal `
    -Settings $settings `
    -Force | Out-Null

Write-Output "Registered TallySync Silent Tally Sync for $currentUser."
Write-Output "The task starts when this user signs in; keep TallyPrime open with the target company loaded."
