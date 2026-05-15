@echo off
setlocal

whoami /groups | find "S-1-16-12288" >nul 2>nul
if errorlevel 1 (
    echo Requesting Administrator rights to modify Windows Firewall ...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

echo Removing Windows Firewall inbound rule "MouseTracker_8501" ...
netsh advfirewall firewall delete rule name="MouseTracker_8501" >nul 2>nul

echo [OK] Rule removed (if it existed).
echo.
pause
endlocal
