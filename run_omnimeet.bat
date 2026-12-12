@echo off
TITLE OmniMeet AI - Real-Time Multilingual Conferencing
color 0B

echo ==============================================================================
echo                      OmniMeet AI — Conference Platform
echo ==============================================================================
echo.

cd /d "%~dp0"

rem Prefer the project's virtual environment when it exists.
set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"

echo [*] Checking Python environment...
"%PYTHON%" --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not installed or not in your PATH.
    pause
    exit /b 1
)

echo [*] Starting OmniMeet Backend Gateway on port 8000...
start "OmniMeet Gateway" cmd /k ""%PYTHON%" -m uvicorn main:app --app-dir backend-gateway --host 0.0.0.0 --port 8000 --reload --reload-dir backend-gateway"

timeout /t 2 >nul

echo [*] Opening OmniMeet in your browser...
start http://localhost:8000

echo.
echo [OK] OmniMeet AI is now running!
echo      - Web Application: http://localhost:8000
echo      - REST & WebSocket API: ws://localhost:8000/ws/room/{roomId}/{userId}
echo      - API Docs: http://localhost:8000/docs
echo.
echo Press any key to close this launcher window (servers will continue running in background).
pause >nul
