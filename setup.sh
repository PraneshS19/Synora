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
python3 -c 'import sys; sys.exit("Python 3.11–3.13 is required." if not (3, 11) <= sys.version_info[:2] <= (3, 13) else 0)'
node -e 'const [major, minor] = process.versions.node.split(".").map(Number); if (!(major > 22 || major === 22 && minor >= 12 || major === 20 && minor >= 19)) { console.error("Node 20.19+ or 22.12+ is required."); process.exit(1) }'
if [ "$DOWNLOAD_MODELS" -eq 1 ]; then WITH_AI=1; fi

if [ ! -x "$VENV_PY" ]; then
  echo "Creating Python virtual environment in backend/.venv..."
  python3 -m venv "$BACKEND_DIR/.venv"
fi

echo "Installing base Python dependencies..."
"$VENV_PY" -m pip install --upgrade 'pip>=26.2' 'setuptools>=84.1.0'
"$VENV_PY" -m pip install -r "$BACKEND_DIR/requirements.txt"

if ! "$VENV_PY" -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('en_core_web_sm') else 1)"; then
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
  "$VENV_PY" "$BACKEND_DIR/download_models.py"
fi

if [ ! -f "$BACKEND_DIR/.env" ]; then
  cp "$BACKEND_DIR/.env.example" "$BACKEND_DIR/.env"
  echo "Created backend/.env from .env.example."
fi

echo "Installing frontend Node dependencies..."
(cd "$REPO_ROOT" && npm ci)

echo "SYNORA setup completed. Run ./start.sh to launch backend and frontend."
