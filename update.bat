@echo off
title Job Manager - updater
cd /d "%~dp0"
rem The brackets matter: an update can replace this file while it runs, and Windows reads a bracketed block in one go.
(
    python --version >nul 2>&1
    if errorlevel 1 (
        echo Python is not installed or not on PATH. Install Python 3.10+ from python.org
        echo and tick "Add Python to PATH" during setup.
        pause
        exit /b 1
    )
    python updater.py %*
    pause
    exit /b
)
