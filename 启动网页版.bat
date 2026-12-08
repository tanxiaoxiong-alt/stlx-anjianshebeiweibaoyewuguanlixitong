@echo off
rem ============================================================
rem  Inspection & Maintenance System - Web Launcher
rem  Runs alongside the Windows desktop version (run.py / exe).
rem  All text in this file MUST stay pure ASCII: cmd.exe parses
rem  .bat with the local codepage (936) and Chinese bytes would
rem  corrupt the following lines. Console output of the tools is
rem  handled by the chcp 65001 below.
rem ============================================================
chcp 65001 >nul
cd /d %~dp0
if not defined VMS_WEB_PORT set VMS_WEB_PORT=8550
set VMS_APP_ROOT=%~dp0
echo Launching web version, your browser will open shortly...
echo Local access: http://127.0.0.1:%VMS_WEB_PORT%
python run_web.py
if errorlevel 1 (
    echo.
    echo [FAILED] Make sure Python and project dependencies are installed:
    echo   pip install -r requirements.txt
    echo Or the port is taken. Try: set VMS_WEB_PORT=8551 and run again
    pause
)