# Run the project on this machine against your own MySQL or PostgreSQL (Windows PowerShell 5.1 or PowerShell 7).
# Reads .env when present; a variable already set in the session wins over .env.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "run_local: '$Exe $($Arguments -join ' ')' exited with $LASTEXITCODE" }
}

if (Test-Path -LiteralPath '.env') {
    foreach ($line in Get-Content -LiteralPath '.env') {
        if ($line -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
            if (-not (Test-Path -LiteralPath "Env:$($Matches[1])")) {
                Set-Item -LiteralPath "Env:$($Matches[1])" -Value $Matches[2]
            }
        }
    }
}

$env:PYTHONUNBUFFERED = '1'
$onWindows = $env:OS -eq 'Windows_NT'
$py = if ($onWindows) { Join-Path '.venv' 'Scripts\python.exe' } else { Join-Path '.venv' 'bin/python' }
if (-not (Test-Path -LiteralPath $py)) {
    Write-Host 'run_local: creating .venv'
    $base = if ($env:PYTHON) { $env:PYTHON } elseif ($onWindows) { 'python' } else { 'python3' }
    Invoke-Checked $base @('-m', 'venv', '.venv')
}
Write-Host 'run_local: installing requirements'
Invoke-Checked $py @('-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '-r', 'requirements.txt')

$wait = if ($env:DB_WAIT_SECONDS) { $env:DB_WAIT_SECONDS } else { '10' }
Invoke-Checked $py @('tools/prepare.py', '--wait', $wait)

$worker = $null
& $py -c 'import sys; from gradatim.modules import MODULES; sys.exit("ingest" not in MODULES)'
if ($LASTEXITCODE -eq 0) {
    $worker = Start-Process -FilePath $py -ArgumentList 'manage.py', 'run_worker' -NoNewWindow -PassThru
}

$addr = if ($env:RUNSERVER_ADDR) { $env:RUNSERVER_ADDR } else { '127.0.0.1:8000' }
Write-Host "run_local: serving on http://$addr/ (Ctrl-C stops the server and the worker)"
try {
    & $py manage.py runserver $addr
}
finally {
    if ($worker -and -not $worker.HasExited) { Stop-Process -Id $worker.Id -Force }
}
