$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "backend\.venv not found. Run .\setup.ps1 first."
}

# Include WinGet FFmpeg path in current session if installed via winget
$WingetFfmpeg = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter "ffmpeg.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($WingetFfmpeg) {
    $env:Path = "$($WingetFfmpeg.DirectoryName);$env:Path"
}

Write-Host "Starting SYNORA Backend (http://127.0.0.1:8000) and Frontend (http://localhost:5173)..." -ForegroundColor Cyan

$NpmCmd = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source
if (-not $NpmCmd) { $NpmCmd = "npm" }

$backendProc = Start-Process -FilePath $VenvPython -ArgumentList "run.py" -WorkingDirectory $BackendDir -PassThru
$frontendProc = Start-Process -FilePath $NpmCmd -ArgumentList "run", "dev" -WorkingDirectory $RepoRoot -PassThru

Write-Host "Backend PID: $($backendProc.Id) | Frontend PID: $($frontendProc.Id)"
Write-Host "Open http://localhost:5173 in your browser. Press Ctrl+C in this window or close spawned windows to stop."

try {
    Wait-Process -Id $backendProc.Id, $frontendProc.Id
} finally {
    if (-not $backendProc.HasExited) { Stop-Process -Id $backendProc.Id -Force -ErrorAction SilentlyContinue }
    if (-not $frontendProc.HasExited) { Stop-Process -Id $frontendProc.Id -Force -ErrorAction SilentlyContinue }
}
