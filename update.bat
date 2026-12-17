@echo off
title Job Manager - update
cd /d "%~dp0"
python --version >nul 2>&1
if errorlevel 1 (
    echo Python is not installed or not on PATH.
    pause
    exit /b 1
)
set "SRC=%~1"
if "%SRC%"=="" (
    echo Drag the new version's zip file ^(or its unzipped folder^) onto this file,
    echo or paste its full path here and press Enter.
    echo.
    set /p "SRC=New version: "
)
if "%SRC%"=="" exit /b 1
echo.
echo Close the Job Manager window before you continue.
echo Your database, serial numbers and settings are never touched by an update.
echo.
echo --- Preview (nothing is changed) ---
python update_app.py "%SRC%"
if errorlevel 1 (
    pause
    exit /b 1
)
echo.
choice /c YN /m "Install this update"
if errorlevel 2 exit /b 0
python update_app.py "%SRC%" --apply
pause
