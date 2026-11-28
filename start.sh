#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$REPO_ROOT/backend"
VENV_PY="$BACKEND_DIR/.venv/bin/python"

if [ ! -x "$VENV_PY" ]; then
  echo "backend/.venv not found. Run ./setup.sh first." >&2
  exit 1
fi

cleanup() {
  [ -n "${BACK_PID:-}" ] && kill "$BACK_PID" 2>/dev/null || true
  [ -n "${FRONT_PID:-}" ] && kill "$FRONT_PID" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Starting SYNORA Backend (http://127.0.0.1:8000) and Frontend (http://localhost:5173)..."
(cd "$BACKEND_DIR" && exec "$VENV_PY" run.py) &
BACK_PID=$!

(cd "$REPO_ROOT" && exec node node_modules/vite/bin/vite.js) &
FRONT_PID=$!

wait -n "$BACK_PID" "$FRONT_PID"
