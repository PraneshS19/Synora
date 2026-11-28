param(
    [switch]$WithAI,
    [switch]$DownloadModels
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RepoRoot "backend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

Write-Host "=== SYNORA Setup (Windows) ===" -ForegroundColor Cyan

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3.10-3.13 is required on PATH."
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw "Node.js and npm are required on PATH."
}

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating Python virtual environment in backend\.venv..."
    python -m venv (Join-Path $BackendDir ".venv")
}

Write-Host "Installing base Python dependencies..."
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -r (Join-Path $BackendDir "requirements.txt")

Write-Host "Checking local spaCy English NER model (en_core_web_sm)..."
& $VenvPython -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('en_core_web_sm') else 1)"
if ($LASTEXITCODE -ne 0) {
    & $VenvPython -m spacy download en_core_web_sm
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install spaCy model 'en_core_web_sm'."
    }
}

if ($WithAI) {
    Write-Host "Installing optional AI packages (PyTorch, Transformers, Whisper, IndicTransToolkit)..."
    & $VenvPython -m pip install -r (Join-Path $BackendDir "requirements-ai.txt")
    # Refresh current session PATH from Registry + WinGet FFmpeg packages before checking
    $regPath = @(
        [Environment]::GetEnvironmentVariable("Path", "Machine"),
        [Environment]::GetEnvironmentVariable("Path", "User")
    ) -join ";"
    if ($regPath) { $env:Path = "$regPath;$env:Path" }
    $wingetFfmpeg = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter "ffmpeg.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($wingetFfmpeg -and ($env:Path -notlike "*$($wingetFfmpeg.DirectoryName)*")) {
        $env:Path = "$($wingetFfmpeg.DirectoryName);$env:Path"
    }
    if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
        Write-Warning "FFmpeg not found on PATH. Install via: winget install Gyan.FFmpeg"
    }
}

if ($DownloadModels) {
    Write-Host "Downloading explicit offline model weights to user cache (no account required)..."
    & $VenvPython -c "from huggingface_hub import snapshot_download; snapshot_download('BAAI/bge-small-en-v1.5'); snapshot_download('prajdabre/rotary-indictrans2-en-indic-dist-200M'); snapshot_download('prajdabre/rotary-indictrans2-indic-en-dist-200M'); print('HuggingFace models ready.')"
    & $VenvPython -c "import whisper; whisper.load_model('base'); print('Whisper base model ready.')"
}

$EnvFile = Join-Path $BackendDir ".env"
$EnvExample = Join-Path $BackendDir ".env.example"
if (-not (Test-Path $EnvFile)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "Created backend\.env from .env.example."
}

Write-Host "Installing frontend Node dependencies..."
Push-Location $RepoRoot
try {
    npm install
} finally {
    Pop-Location
}

Write-Host "SYNORA setup completed. Run .\start.ps1 to launch backend and frontend." -ForegroundColor Green
