$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "backend\.venv not found. Run .\setup.ps1 first."
}

foreach ($servicePort in @(8000, 5173)) {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $servicePort)
    try {
        $listener.Start()
    } catch {
        throw "Port $servicePort is unavailable. Stop the conflicting service before launching SYNORA."
    } finally {
        $listener.Stop()
    }
}

# Include WinGet FFmpeg path in current session if installed via winget
$WingetFfmpeg = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter "ffmpeg.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($WingetFfmpeg) {
    $env:Path = "$($WingetFfmpeg.DirectoryName);$env:Path"
}

Write-Host "Starting SYNORA Backend (http://127.0.0.1:8000) and Frontend (http://localhost:5173)..." -ForegroundColor Cyan

$Node = (Get-Command node -ErrorAction Stop).Source
$backendProc = $null
$frontendProc = $null

try {
    $backendProc = Start-Process -FilePath $VenvPython -ArgumentList "run.py" -WorkingDirectory $BackendDir -WindowStyle Hidden -PassThru
    $frontendProc = Start-Process -FilePath $Node -ArgumentList "node_modules/vite/bin/vite.js" -WorkingDirectory $RepoRoot -WindowStyle Hidden -PassThru
    Write-Host "Open http://localhost:5173 in your browser. Press Ctrl+C to stop both services."
    while (-not $backendProc.HasExited -and -not $frontendProc.HasExited) { Start-Sleep -Milliseconds 250 }
    if ($backendProc.HasExited) { throw "Backend exited with code $($backendProc.ExitCode)." }
    throw "Frontend exited with code $($frontendProc.ExitCode)."
} finally {
    if ($backendProc -and -not $backendProc.HasExited) { Stop-Process -Id $backendProc.Id -ErrorAction SilentlyContinue }
    if ($frontendProc -and -not $frontendProc.HasExited) { Stop-Process -Id $frontendProc.Id -ErrorAction SilentlyContinue }
}
