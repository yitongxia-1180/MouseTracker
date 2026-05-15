@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0"

echo.
echo ========================================
echo   MouseTracker - TEST MODE
echo ========================================
echo.
echo [WARNING] In TEST MODE, every new user registration is automatically
echo           approved within a few seconds, with NO admin review.
echo           Bound to 0.0.0.0 so LAN testers can reach you (subject to
echo           your firewall rule).
echo           DO NOT leave this running on an untrusted network or with
echo           the default admin password unchanged.
echo.

REM --- Locate Python launcher ---
set "PY_EXE="
where py >nul 2>nul
if not errorlevel 1 (set "PY_EXE=py -3" & goto :found_python)
where python >nul 2>nul
if not errorlevel 1 (set "PY_EXE=python" & goto :found_python)
echo [ERROR] Python not on PATH.
pause
exit /b 1
:found_python

REM --- Verify venv exists ---
if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] .venv not found. Please run Run.bat once first to set things up.
    pause
    exit /b 1
)
set "VENV_PY=.venv\Scripts\python.exe"

REM --- Migration (idempotent) ---
"%VENV_PY%" -c "import sys; sys.path.insert(0, '.'); from ops.db_migration import run_migration; r = run_migration(); print(r['message']); sys.exit(0 if r['success'] else 1)"
if errorlevel 1 (echo [ERROR] Migration failed. & pause & exit /b 1)

REM --- Ensure default admin ---
"%VENV_PY%" -c "import sys; sys.path.insert(0, '.'); from ops.manage_users import ensure_default_admin; ensure_default_admin()"

REM --- Print LAN URLs for testers ---
echo.
echo Testers can reach you at:
powershell -NoProfile -Command "Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*'} | ForEach-Object {'   http://' + $_.IPAddress + ':8501'}"
echo (And http://localhost:8501 from this machine.)
echo.
echo ========================================
echo   Streamlit + auto-approval are running.
echo   Close THIS window to stop everything.
echo ========================================
echo.

REM --- Run Streamlit and the auto-approve loop together ---
"%VENV_PY%" "_test_mode_helper.py"

echo.
echo [INFO] Test mode stopped.
pause
endlocal
