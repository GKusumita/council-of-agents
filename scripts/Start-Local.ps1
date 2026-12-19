param([int]$Port = 8080, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) {
    $Launcher = Get-Command py -ErrorAction SilentlyContinue
    if (-not $Launcher) { $Launcher = Get-Command python -ErrorAction SilentlyContinue }
    if (-not $Launcher) { throw 'Install Python 3.11+, then run this launcher again.' }
    if ($Launcher.Name -eq 'py.exe') { & $Launcher.Source -3 -m venv (Join-Path $ProjectRoot '.venv') }
    else { & $Launcher.Source -m venv (Join-Path $ProjectRoot '.venv') }
    if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed.' }
}
$Requirements = Join-Path $ProjectRoot 'requirements.txt'
$RequirementsHash = (Get-FileHash -LiteralPath $Requirements -Algorithm SHA256).Hash
$InstalledHash = Join-Path $ProjectRoot '.venv\council-requirements.sha256'
if (-not (Test-Path -LiteralPath $InstalledHash) -or (Get-Content -LiteralPath $InstalledHash -Raw).Trim() -ne $RequirementsHash) {
    & $Python -m pip install --disable-pip-version-check -r $Requirements
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
    Set-Content -LiteralPath $InstalledHash -Value $RequirementsHash
}
$PathJson = & $Python (Join-Path $PSScriptRoot 'preflight.py')
if ($LASTEXITCODE -ne 0) { throw 'Preflight failed. Repair the reported dependency or integrity issue.' }
$Paths = $PathJson | ConvertFrom-Json
$PidFile = Join-Path $Paths.root 'dashboard.json'
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $Port is already occupied."
}
& $Python (Join-Path $PSScriptRoot 'migrate_state.py')
if ($LASTEXITCODE -ne 0) { throw 'State migration failed; original files remain intact.' }
$OutputLog = Join-Path $Paths.logs 'dashboard.out.log'
$ErrorLog = Join-Path $Paths.logs 'dashboard.err.log'
$ServerScript = Join-Path $PSScriptRoot 'runtime_server.py'
$Process = Start-Process -FilePath $Python -ArgumentList @('-B', ('"' + $ServerScript + '"'), '--port', $Port) -WorkingDirectory $ProjectRoot -WindowStyle Hidden -RedirectStandardOutput $OutputLog -RedirectStandardError $ErrorLog -PassThru
for ($attempt=0; $attempt -lt 40; $attempt++) {
    $Process.Refresh()
    if ($Process.HasExited) { throw "Runtime exited. Check $ErrorLog" }
    try {
        $Health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/canonical-checks" -TimeoutSec 2
        if ($Health.integrity -eq 'ok' -and $Health.canonical_database -eq $Paths.database) {
            $Listener = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $Port -State Listen | Select-Object -First 1
            $Actual = Get-Process -Id $Listener.OwningProcess
            @{ pid=$Actual.Id; started=$Actual.StartTime.ToUniversalTime().ToString('o'); port=$Port; root=$ProjectRoot } | ConvertTo-Json | Set-Content -LiteralPath $PidFile -Encoding UTF8
            if (-not $NoBrowser) { Start-Process "http://127.0.0.1:$Port" }
            Write-Host "Council is running at http://127.0.0.1:$Port"
            exit 0
        }
    } catch { }
    Start-Sleep -Milliseconds 500
}
throw "Startup health check failed. Inspect $ErrorLog"
