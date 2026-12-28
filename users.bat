@echo off
title Job Manager - sign-in accounts
cd /d "%~dp0"
echo Sign-in accounts: add one, reset a password, remove one, or list them.
echo.
python tools\users.py
pause
