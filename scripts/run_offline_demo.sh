#!/usr/bin/env bash
# Kindling offline demo launcher (Unix/macOS)
# Starts the FastAPI app from the seeded SQLite snapshot with no external calls.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export OFFLINE=true
export LLM_PROVIDER=mock
export DB_PATH="${SCRIPT_DIR}/../data/seed.sqlite"

echo "Starting Kindling in OFFLINE mode using ${DB_PATH}"
echo "Visit http://127.0.0.1:8000 after startup"

if [ ! -f "${SCRIPT_DIR}/../frontend/dist/index.html" ]; then
    echo "Building frontend static bundle..."
    npm --prefix "${SCRIPT_DIR}/../frontend" run build
fi

cd "${SCRIPT_DIR}/.."
exec python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
