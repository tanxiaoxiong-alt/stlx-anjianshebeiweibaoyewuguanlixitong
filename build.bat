@echo off
rem ------------------------------------------------------------
rem  Inspection & Maintenance System - one-click build
rem  FastAPI backend + built Vue frontend -> SINGLE-FILE exe
rem
rem  Keep this file PURE ASCII: cmd.exe parses .bat with the
rem  local codepage (936) and non-ASCII bytes corrupt the file.
rem ------------------------------------------------------------
chcp 65001 >nul
setlocal enabledelayedexpansion
rem Force UTF-8 in Python: avoids GBK decode errors when PyInstaller
rem reads subprocess output (Chinese paths) on a 936 codepage console.
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"

rem exe name comes from build.spec (Chinese) - keep this .bat pure ASCII
for /f "usebackq delims=" %%i in (`python -c "s=open('build.spec',encoding='utf-8').read(); print(s.split('APP_NAME = ')[1].split(chr(34))[1])"`) do set "EXE_NAME=%%i.exe"
set "EXE_PATH=dist\%EXE_NAME%"

echo ============================================================
echo  Build: FastAPI + Vue  -^>  dist\%EXE_NAME%  (single file)
echo ============================================================

where python >nul 2>&1
if errorlevel 1 (
    echo [Error] Python not found in PATH.
    pause & exit /b 1
)
where node >nul 2>&1
if errorlevel 1 (
    echo [Error] Node.js not found in PATH.
    pause & exit /b 1
)

python -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo [Error] PyInstaller missing. Run: pip install -r requirements.txt
    pause & exit /b 1
)
python -c "import webview" >nul 2>&1
if errorlevel 1 (
    echo [Warn] pywebview missing - the desktop window will not open.
    echo        Run: pip install pywebview
)
python -c "import pystray" >nul 2>&1
if errorlevel 1 (
    echo [Warn] pystray missing - system tray will be disabled.
    echo        Run: pip install pystray
)

echo.
echo [1/4] Building frontend ...
pushd web
if not exist node_modules (
    call npm install
    if errorlevel 1 (
        popd
        echo [Error] npm install failed.
        pause & exit /b 1
    )
)
call npm run build
if errorlevel 1 (
    popd
    echo [Error] npm run build failed.
    pause & exit /b 1
)
popd
if not exist "web\dist\index.html" (
    echo [Error] web\dist\index.html not found after build.
    pause & exit /b 1
)

echo.
echo [2/4] Cleaning old artifacts ...
rem A running exe keeps dist\ locked and breaks the cleanup - check first.
tasklist /FI "IMAGENAME eq %EXE_NAME%" 2>nul | find /I "%EXE_NAME%" >nul
if not errorlevel 1 (
    echo [Error] %EXE_NAME% is still running.
    echo         Close the window / quit from the tray icon, then run this again.
    pause & exit /b 1
)
if exist build rd /s /q build
rem Single-file build keeps the database NEXT TO the exe (dist\data).
rem Older onedir builds kept it in dist\VMS_Web\data - handle both.
set "DISTDATA=dist"
if not exist "dist\data\vms.db" if exist "dist\VMS_Web\data\vms.db" set "DISTDATA=dist\VMS_Web"
if exist "%DISTDATA%\data\vms.db" (
    rem Only overwrite the good backup when live data is non-empty.
    rem An empty/fresh db must never replace a real backup with business data.
    python -c "import sqlite3,sys; p=sys.argv[1]; c=sqlite3.connect(p); n=c.execute('select count(*) from equipment').fetchone()[0]; sys.exit(0 if n>0 else 1)" "%DISTDATA%\data\vms.db" >nul 2>&1
    if not errorlevel 1 (
        echo [Warn] Live data found in %DISTDATA% - copying to backups\dist_data_backup
        robocopy "%DISTDATA%\data" "backups\dist_data_backup\data" /E /NFL /NDL /NJH /NJS >nul
        robocopy "%DISTDATA%\attachments" "backups\dist_data_backup\attachments" /E /NFL /NDL /NJH /NJS >nul
    ) else (
        echo [Warn] Live db is empty - keeping existing backup untouched
    )
)
if exist dist rd /s /q dist

echo.
echo [3/4] Packaging single-file exe (may take a few minutes) ...
pyinstaller build.spec --clean --noconfirm
if errorlevel 1 (
    echo [Error] PyInstaller failed. See the log above.
    pause & exit /b 1
)
if not exist "%EXE_PATH%" (
    echo [Error] %EXE_PATH% was not produced.
    pause & exit /b 1
)

echo.
echo [4/4] Restoring business data next to the exe ...
if exist "backups\dist_data_backup\data\vms.db" (
    if not exist "dist\data" mkdir "dist\data"
    if exist "dist\data\vms.db-wal" del /q "dist\data\vms.db-wal" >nul 2>&1
    if exist "dist\data\vms.db-shm" del /q "dist\data\vms.db-shm" >nul 2>&1
    copy /Y "backups\dist_data_backup\data\vms.db" "dist\data\vms.db" >nul
    if not exist "dist\attachments" mkdir "dist\attachments"
    xcopy /E /Y /Q "backups\dist_data_backup\attachments\*" "dist\attachments\" >nul 2>&1
    echo       data restored from backups\dist_data_backup
) else (
    echo       no previous data found - a fresh database is created on first run
)

echo.
echo ============================================================
echo  Done: %EXE_PATH%
echo  Single file - copy it anywhere. data\, attachments\ and
echo  backups\ are created next to the exe on first run, so keep
echo  them together when moving the program.
echo ============================================================
pause
