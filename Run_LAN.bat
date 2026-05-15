@echo off
setlocal EnableExtensions DisableDelayedExpansion

cd /d "%~dp0"

echo.
echo ========================================
echo   MouseTracker - LAN mode
echo ========================================
echo.
echo [WARNING] LAN mode exposes the app to anyone on your network.
echo           Make sure you have changed the default admin password
echo           BEFORE inviting other people to connect.
echo           Default credentials (admin/admin123) must be retired.
echo.

REM --- 1. Locate Python launcher ---------------------------------
set "PY_EXE="
where py >nul 2>nul
if not errorlevel 1 (set "PY_EXE=py -3" & goto :found_python)
where python >nul 2>nul
if not errorlevel 1 (set "PY_EXE=python" & goto :found_python)
echo [ERROR] Python not on PATH.
pause
exit /b 1
:found_python

REM --- 2. Verify venv exists -------------------------------------
if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment .venv not found.
    echo         Please run Run.bat once first to set things up.
    pause
    exit /b 1
)
set "VENV_PY=.venv\Scripts\python.exe"

REM --- 3. Run migration (idempotent) -----------------------------
"%VENV_PY%" -c "import sys; sys.path.insert(0, '.'); from ops.db_migration import run_migration; r = run_migration(); print(r['message']); sys.exit(0 if r['success'] else 1)"
if errorlevel 1 (echo [ERROR] Migration failed. & pause & exit /b 1)

REM --- 4. Detect LAN IPs and print URLs --------------------------
echo.
echo Friends can connect using one of these URLs:
powershell -NoProfile -Command "Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*'} | ForEach-Object {'   http://' + $_.IPAddress + ':8501'}"
echo.
echo (You can also use http://localhost:8501 from this machine.)
echo Press Ctrl+C to stop the server.
echo ========================================
echo.

REM --- 5. Launch Streamlit bound to 0.0.0.0 ----------------------
"%VENV_PY%" -m streamlit run app.py ^
    --server.address=0.0.0.0 ^
    --server.port=8501 ^
    --server.headless=true ^
    --browser.gatherUsageStats=false

echo.
echo [INFO] Streamlit has stopped.
pause
endlocal
