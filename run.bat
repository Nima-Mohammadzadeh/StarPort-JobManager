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
python -c "import flask, openpyxl, waitress, segno, pypdf" >nul 2>&1
if errorlevel 1 (
    echo Installing the Python packages Job Manager needs...
    python -m pip install -r requirements.txt --quiet
)
rem One line, because an update can replace this file while it runs. 42 = closed by the updater.
python app.py & if errorlevel 42 if not errorlevel 43 exit /b
echo.
echo Job Manager stopped.
pause
