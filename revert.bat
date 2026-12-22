@echo off
title Job Manager - go back a version
python --version >nul 2>&1
if errorlevel 1 (
    echo Python is not installed or not on PATH.
    pause
    exit /b 1
)
if not exist "%TEMP%\jobmanager_update" mkdir "%TEMP%\jobmanager_update"
copy /y "%~dp0update.py" "%TEMP%\jobmanager_update\update.py" >nul
rem One line, because this file may be replaced while it runs.
python -I "%TEMP%\jobmanager_update\update.py" "%~dp0." revert & pause & exit /b
