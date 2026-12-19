$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$PathJson = & $Python (Join-Path $PSScriptRoot 'preflight.py') --paths
if ($LASTEXITCODE -ne 0) { throw 'Cannot resolve runtime path.' }
$Paths = $PathJson | ConvertFrom-Json
$PidFile = Join-Path $Paths.root 'dashboard.json'
if (-not (Test-Path -LiteralPath $PidFile)) { Write-Host 'No managed runtime found.'; exit 0 }
$Record = Get-Content -Raw -LiteralPath $PidFile | ConvertFrom-Json
$Process = Get-Process -Id $Record.pid -ErrorAction SilentlyContinue
if ($Process) {
    # ConvertFrom-Json returns a DateTime on modern PowerShell and an ISO string on Windows PowerShell.
    $Started = $Record.started
    if ($Started -is [datetime]) { $Started = $Started.ToUniversalTime().ToString('o') }
    if ($Process.StartTime.ToUniversalTime().ToString('o') -ne $Started) { throw 'PID was reused; refusing to stop another process.' }
    $Details = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $Record.pid)
    if ($Details.CommandLine -notlike '*runtime_server.py*' -or $Details.CommandLine -notlike ('*' + $ProjectRoot + '*')) {
        throw 'Process identity does not match this Council runtime.'
    }
    Set-Content -LiteralPath (Join-Path $Paths.root ('stop-' + $Record.pid)) -Value 'stop'
    try { Wait-Process -Id $Record.pid -Timeout 110 -ErrorAction Stop }
    catch { throw 'Graceful shutdown timed out; no unrelated processes were terminated.' }
}
Remove-Item -LiteralPath $PidFile -Force
Write-Host 'Council stopped gracefully.'
