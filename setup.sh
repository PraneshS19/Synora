#!/usr/bin/env bash
set -euo pipefail

WITH_AI=0
DOWNLOAD_MODELS=0

for arg in "$@"; do
  case "$arg" in
    --with-ai) WITH_AI=1 ;;
    --download-models) DOWNLOAD_MODELS=1 ;;
    *) echo "Unknown option: $arg (supported: --with-ai, --download-models)" >&2; exit 1 ;;
  esac
done

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$REPO_ROOT/backend"
VENV_PY="$BACKEND_DIR/.venv/bin/python"

echo "=== SYNORA Setup (Linux / Fedora / Ubuntu) ==="
command -v python3 >/dev/null 2>&1 || { echo "python3 is required." >&2; exit 1; }
command -v npm >/dev/null 2>&1 || { echo "npm (Node.js) is required." >&2; exit 1; }

if [ ! -x "$VENV_PY" ]; then
  echo "Creating Python virtual environment in backend/.venv..."
  python3 -m venv "$BACKEND_DIR/.venv"
fi

echo "Installing base Python dependencies..."
"$VENV_PY" -m pip install --upgrade pip
"$VENV_PY" -m pip install -r "$BACKEND_DIR/requirements.txt"

if [ "$("$VENV_PY" -c "import spacy; print(int(spacy.util.is_package('en_core_web_sm')))" 2>/dev/null || echo 0)" != "1" ]; then
  "$VENV_PY" -m spacy download en_core_web_sm
fi

if [ "$WITH_AI" -eq 1 ]; then
  echo "Installing optional AI dependencies..."
  "$VENV_PY" -m pip install -r "$BACKEND_DIR/requirements-ai.txt"
  if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "Warning: ffmpeg not found on PATH (Fedora: sudo dnf install ffmpeg; Ubuntu: sudo apt install ffmpeg)" >&2
  fi
fi

if [ "$DOWNLOAD_MODELS" -eq 1 ]; then
  echo "Downloading explicit offline model weights (no account required)..."
  "$VENV_PY" -c "from huggingface_hub import snapshot_download; snapshot_download('BAAI/bge-small-en-v1.5'); snapshot_download('prajdabre/rotary-indictrans2-en-indic-dist-200M'); snapshot_download('prajdabre/rotary-indictrans2-indic-en-dist-200M'); print('HuggingFace models ready.')"
  "$VENV_PY" -c "import whisper; whisper.load_model('base'); print('Whisper base model ready.')"
fi

if [ ! -f "$BACKEND_DIR/.env" ]; then
  cp "$BACKEND_DIR/.env.example" "$BACKEND_DIR/.env"
  echo "Created backend/.env from .env.example."
fi

echo "Installing frontend Node dependencies..."
(cd "$REPO_ROOT" && npm install)

echo "SYNORA setup completed. Run ./start.sh to launch backend and frontend."
