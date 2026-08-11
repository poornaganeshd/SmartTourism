#!/usr/bin/env bash
# One-command launcher: sets up both halves on first run, then starts them.
#
#   ./run.sh          start the API and the web app
#   ./run.sh setup    install dependencies and seed the database only
#   ./run.sh seed     reset and reseed the demo data
#   ./run.sh test     run the backend test suite

set -euo pipefail
cd "$(dirname "$0")"

ROOT="$PWD"
VENV="$ROOT/.venv"
PY="$VENV/bin/python"

log() { printf '\033[36m==>\033[0m %s\n' "$1"; }

setup_backend() {
  if [ ! -x "$PY" ]; then
    log "Creating the Python virtual environment"
    python3 -m venv "$VENV"
  fi
  log "Installing backend dependencies"
  "$VENV/bin/pip" install -q --upgrade pip
  "$VENV/bin/pip" install -q -r "$ROOT/backend/requirements.txt"
}

setup_frontend() {
  if [ ! -d "$ROOT/frontend/node_modules" ]; then
    log "Installing frontend dependencies"
    (cd "$ROOT/frontend" && npm install)
  fi
}

seed() {
  log "Seeding demo data"
  (cd "$ROOT/backend" && "$PY" -m app.seed "$@")
}

case "${1:-start}" in
  setup)
    setup_backend
    setup_frontend
    seed
    log "Setup complete. Run ./run.sh to start."
    ;;

  seed)
    seed --reset
    ;;

  test)
    setup_backend
    (cd "$ROOT/backend" && "$PY" -m pytest tests -q)
    ;;

  start)
    setup_backend
    setup_frontend
    # Seed only if the database has not been created yet.
    [ -f "$ROOT/backend/smart_tourism.db" ] || seed

    log "API      → http://127.0.0.1:8000  (docs at /docs)"
    log "Web app  → http://127.0.0.1:5173"
    echo

    (cd "$ROOT/backend" && "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8000) &
    API_PID=$!
    (cd "$ROOT/frontend" && npm run dev) &
    WEB_PID=$!

    trap 'kill $API_PID $WEB_PID 2>/dev/null || true' EXIT INT TERM
    wait
    ;;

  *)
    echo "Usage: ./run.sh [start|setup|seed|test]" >&2
    exit 1
    ;;
esac
