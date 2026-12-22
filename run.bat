@echo off
title Job Manager
cd /d "%~dp0"
python --version >nul 2>&1
if errorlevel 1 (
    echo Python is not installed or not on PATH. Install Python 3.10+ from python.org
    echo and tick "Add Python to PATH" during setup.
    pause
    exit /b 1
)
python -c "import flask, openpyxl, waitress, segno" >nul 2>&1
if errorlevel 1 (
    echo Installing Flask, openpyxl, waitress and segno...
    python -m pip install -r requirements.txt --quiet
)
rem Exit code 75 = closed by the updater, which starts it again in a new window.
rem The brackets matter: an update can replace this file while it runs, and Windows reads a bracketed block in one go.
(
    python app.py
    if errorlevel 75 if not errorlevel 76 exit /b
    echo.
    echo Job Manager stopped.
    pause
    exit /b
)
