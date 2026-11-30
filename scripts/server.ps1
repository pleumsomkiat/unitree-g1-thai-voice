param(
    [ValidateSet('Start', 'Stop', 'Status')][string]$Action = 'Start',
    [switch]$Wait,
    [ValidateRange(1, 180)][int]$TimeoutSeconds = 60
)
$ErrorActionPreference = 'Stop'
$projectDirectory = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectDirectory

function Invoke-ServerControl([string[]]$ControlArguments) {
    & wsl.exe -d Ubuntu-22.04 --cd $projectDirectory -- python3 scripts/server_control.py @ControlArguments
    if ($LASTEXITCODE -ne 0) { throw "Server command failed (exit $LASTEXITCODE). See .runtime/*-server.err" }
}

if ($Action -eq 'Stop') { Invoke-ServerControl -ControlArguments @('stop'); return }
if ($Action -eq 'Status') { Invoke-ServerControl -ControlArguments @('status'); return }

$state = (Invoke-ServerControl -ControlArguments @('ports')) | ConvertFrom-Json
New-Item -ItemType Directory -Path (Join-Path $projectDirectory '.runtime') -Force | Out-Null
foreach ($service in @('backend', 'frontend')) {
    $info = $state.$service
    if ($info.listening) {
        if (-not $info.owned) { throw "Port $($info.port) is used by another process; no changes made to that process." }
        continue
    }
    $launchArguments = '-d Ubuntu-22.04 --cd "' + $projectDirectory + '" -- bash scripts/run_' + $service + '.sh'
    Start-Process -FilePath wsl.exe -ArgumentList $launchArguments -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $projectDirectory ".runtime/$service-server.log") `
        -RedirectStandardError (Join-Path $projectDirectory ".runtime/$service-server.err") | Out-Null
}
if ($Wait) { Invoke-ServerControl -ControlArguments @('wait', '--timeout', "$TimeoutSeconds") }
else { Write-Output 'Services requested. URL: http://localhost:3000 (use -Wait to check readiness).' }
