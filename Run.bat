@echo off
setlocal EnableExtensions DisableDelayedExpansion

REM NOTE: A line like "the system cannot find the path specified" may appear
REM ABOVE this banner. It comes from a stale entry in your CMD AutoRun
REM registry key (often left behind by old Anaconda/conda installs) and is
REM completely harmless. You can ignore it.

cd /d "%~dp0"

echo.
echo ========================================
echo   MouseTracker - Starting up
echo ========================================
echo.

REM --- 0. Soft elevation warning ---------------------------------
set "ELEVATED=0"
whoami /groups 2>nul | find "S-1-16-12288" >nul 2>nul
if not errorlevel 1 set "ELEVATED=1"
if "%ELEVATED%"=="1" (
    echo [WARNING] You appear to be running with elevated privileges.
    echo           If localhost:8501 fails to load after startup, close this
    echo           window and DOUBLE-CLICK Run.bat normally instead of using
    echo           "Run as administrator".
    echo.
)

REM --- 1. Locate Python launcher ---------------------------------
set "PY_EXE="
where py >nul 2>nul
if not errorlevel 1 (
    set "PY_EXE=py -3"
    goto :found_python
)
where python >nul 2>nul
if not errorlevel 1 (
    set "PY_EXE=python"
    goto :found_python
)

echo [ERROR] Python is not installed or not on PATH.
echo Please install Python 3.10+ from https://www.python.org/downloads/
echo During install, check "Add python.exe to PATH".
echo.
pause
exit /b 1

:found_python
echo [OK] Python launcher: %PY_EXE%

REM --- 2. Create venv if missing ---------------------------------
if not exist ".venv\Scripts\python.exe" (
    echo.
    echo [INFO] Virtual environment not found. Creating .venv ...
    %PY_EXE% -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
    set "VENV_FRESH=1"
) else (
    set "VENV_FRESH=0"
)

set "VENV_PY=.venv\Scripts\python.exe"

REM --- 3. Install / verify dependencies --------------------------
if "%VENV_FRESH%"=="1" (
    echo.
    echo [INFO] Installing dependencies. This may take 5-10 minutes ...
    "%VENV_PY%" -m pip install --upgrade pip
    "%VENV_PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies. See messages above.
        pause
        exit /b 1
    )
) else (
    "%VENV_PY%" -c "import streamlit, pandas" >nul 2>nul
    if errorlevel 1 (
        echo.
        echo [INFO] Dependencies missing or incomplete. Installing ...
        "%VENV_PY%" -m pip install -r requirements.txt
        if errorlevel 1 (
            echo [ERROR] Failed to install dependencies.
            pause
            exit /b 1
        )
    )
)

REM --- 4. Initialize / migrate database --------------------------
echo.
echo [INFO] Checking database schema ...
"%VENV_PY%" -c "import sys; sys.path.insert(0, '.'); from ops.db_migration import run_migration; r = run_migration(); print(r['message']); sys.exit(0 if r['success'] else 1)"
if errorlevel 1 (
    echo [ERROR] Database migration failed.
    pause
    exit /b 1
)

REM --- 5. Ensure default admin -----------------------------------
"%VENV_PY%" -c "import sys; sys.path.insert(0, '.'); from ops.manage_users import ensure_default_admin; ensure_default_admin()"

REM --- 6. Launch Streamlit ---------------------------------------
echo.
echo ========================================
echo   Streamlit will start at: http://localhost:8501
echo   Open it in your browser yourself.
echo   Press Ctrl+C in this window to stop the server.
echo ========================================
echo.

"%VENV_PY%" -m streamlit run app.py ^
    --server.address=localhost ^
    --server.port=8501 ^
    --server.headless=true ^
    --browser.gatherUsageStats=false

echo.
echo [INFO] Streamlit has stopped.
pause
endlocal
