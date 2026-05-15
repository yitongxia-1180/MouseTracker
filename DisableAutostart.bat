@echo off
setlocal

set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "SHORTCUT=%STARTUP%\MouseTracker.lnk"

if exist "%SHORTCUT%" (
    del "%SHORTCUT%"
    echo [OK] Autostart disabled. MouseTracker will not launch on login.
) else (
    echo [INFO] No autostart shortcut found. Nothing to do.
)

echo.
pause
endlocal
