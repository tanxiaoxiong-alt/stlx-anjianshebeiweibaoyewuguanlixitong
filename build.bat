@echo off
rem Keep this file PURE ASCII - see note in the web launcher.
rem Chinese bytes under cmd.exe codepage 936 corrupt following lines.
chcp 65001 >nul
setlocal enabledelayedexpansion

echo ========================================
echo Security Inspection and Maintenance System - EXE Build Script
echo ========================================

set PROJECT_DIR=%~dp0
cd /d "%PROJECT_DIR%"

:: Check if pyinstaller is installed
pyinstaller --version >nul 2>&1
if errorlevel 1 (
    echo [Error] pyinstaller is not installed. Please run: pip install -r requirements.txt
    pause
    exit /b 1
)

:: Clean old build artifacts
:: NOTE: Do NOT delete *.spec -- build.spec is the actual packaging config.
:: Deleting it will cause "pyinstaller build.spec" to fail.
if exist build rd /s /q build
if exist dist rd /s /q dist

echo [Building] Packaging with PyInstaller...
pyinstaller build.spec --clean --noconfirm

if errorlevel 1 (
    echo [Error] Build failed
    pause
    exit /b 1
)

echo ========================================
echo [Done] EXE output: %PROJECT_DIR%dist\
echo [Web] For browser access run_web.py from the source dir;
echo       set VMS_APP_ROOT=%PROJECT_DIR%dist shares packaged data
echo ========================================
pause