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
$hasSpacy = & $VenvPython -c "import spacy; print(int(spacy.util.is_package('en_core_web_sm')))" 2>$null
if ($hasSpacy -ne "1") {
    & $VenvPython -m spacy download en_core_web_sm
}

if ($WithAI) {
    Write-Host "Installing optional AI packages (PyTorch, Transformers, Whisper, IndicTransToolkit)..."
    & $VenvPython -m pip install -r (Join-Path $BackendDir "requirements-ai.txt")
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
