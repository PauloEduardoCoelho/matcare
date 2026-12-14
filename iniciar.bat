@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 local_app.py
) else (
    python local_app.py
)
pause
