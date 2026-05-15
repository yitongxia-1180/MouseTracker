@echo off
setlocal

whoami /groups | find "S-1-16-12288" >nul 2>nul
if errorlevel 1 (
    echo Requesting Administrator rights to modify Windows Firewall ...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)

echo Adding Windows Firewall inbound rule for TCP 8501 ...
netsh advfirewall firewall add rule name="MouseTracker_8501" dir=in action=allow protocol=TCP localport=8501
if errorlevel 1 (
    echo [ERROR] Failed to add firewall rule.
    pause
    exit /b 1
)

echo.
echo [OK] Firewall rule "MouseTracker_8501" added.
echo Your LAN peers can now reach this machine on TCP port 8501.
echo To remove the rule later, run RemoveFirewallRule.bat.
echo.
pause
endlocal
