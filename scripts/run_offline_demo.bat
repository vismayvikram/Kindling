@echo off
REM Kindling offline demo launcher (Windows)
REM Starts the FastAPI app from the seeded SQLite snapshot with no external calls.

SET OFFLINE=true
SET LLM_PROVIDER=mock
SET DB_PATH=%~dp0..\data\seed.sqlite

echo Starting Kindling in OFFLINE mode using %DB_PATH%
echo Visit http://127.0.0.1:8000 after startup

if not exist "%~dp0..\frontend\dist\index.html" (
    echo Building frontend static bundle...
    call npm --prefix "%~dp0..\frontend" run build
)

cd /d "%~dp0.."
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
