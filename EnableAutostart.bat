@echo off
setlocal
cd /d "%~dp0"

set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "TARGET=%~dp0Run.bat"
set "SHORTCUT=%STARTUP%\MouseTracker.lnk"

echo Creating autostart shortcut ...
echo Target:   %TARGET%
echo Shortcut: %SHORTCUT%
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "$s = $ws.CreateShortcut('%SHORTCUT%');" ^
  "$s.TargetPath = '%TARGET%';" ^
  "$s.WorkingDirectory = '%~dp0';" ^
  "$s.WindowStyle = 7;" ^
  "$s.Description = 'MouseTracker - autostart on login';" ^
  "$s.Save()"

if errorlevel 1 (
    echo [ERROR] Failed to create shortcut.
    pause
    exit /b 1
)

echo.
echo [OK] Autostart enabled. MouseTracker will launch on next login.
echo.
pause
endlocal
