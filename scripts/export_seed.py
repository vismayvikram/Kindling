#!/usr/bin/env python3
"""
scripts/export_seed.py
Export the current live database as a reproducible seed snapshot and
write a platform-specific offline demo run script.

Usage:
    python scripts/export_seed.py [--db PATH]

Produces:
    data/seed.sqlite          – read-only snapshot used for offline demo
    scripts/run_offline_demo.bat  – Windows launcher (sets OFFLINE=true, LLM_PROVIDER=mock)
    scripts/run_offline_demo.sh   – Unix/macOS launcher
"""

import argparse
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    parser = argparse.ArgumentParser(description="Export seed database for offline demo")
    parser.add_argument(
        "--db",
        default=os.getenv("DB_PATH", str(ROOT / "data" / "kindling.db")),
        help="Source database path (default: data/kindling.db or $DB_PATH)",
    )
    args = parser.parse_args()

    src = Path(args.db).resolve()
    if not src.exists():
        print(f"ERROR: Source database not found: {src}", file=sys.stderr)
        sys.exit(1)

    seed_path = ROOT / "data" / "seed.sqlite"
    seed_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"Copying {src} -> {seed_path} ...")
    shutil.copy2(str(src), str(seed_path))
    size_kb = seed_path.stat().st_size // 1024
    print(f"  Seed written ({size_kb} KB)")

    # ------------------------------------------------------------------ #
    # Windows .bat launcher
    # ------------------------------------------------------------------ #
    bat_path = ROOT / "scripts" / "run_offline_demo.bat"
    bat_content = """\
@echo off
REM Kindling offline demo launcher (Windows)
REM Starts the FastAPI app from the seeded SQLite snapshot with no external calls.

SET OFFLINE=true
SET LLM_PROVIDER=mock
SET DB_PATH=%~dp0..\\data\\seed.sqlite

echo Starting Kindling in OFFLINE mode using %DB_PATH%
echo Visit http://127.0.0.1:8000 after startup

cd /d "%~dp0.."
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
    bat_path.write_text(bat_content, encoding="utf-8")
    print(f"  Windows launcher: {bat_path.relative_to(ROOT)}")

    # ------------------------------------------------------------------ #
    # Unix/macOS .sh launcher
    # ------------------------------------------------------------------ #
    sh_path = ROOT / "scripts" / "run_offline_demo.sh"
    sh_content = """\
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

cd "${SCRIPT_DIR}/.."
exec python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
    sh_path.write_text(sh_content, encoding="utf-8")
    try:
        sh_path.chmod(0o755)
    except Exception:
        pass  # chmod may not work on Windows; that's fine
    print(f"  Unix launcher:    {sh_path.relative_to(ROOT)}")

    print("\nDone. To start the offline demo:")
    print("  Windows: scripts\\run_offline_demo.bat")
    print("  Unix:    bash scripts/run_offline_demo.sh")


if __name__ == "__main__":
    main()
