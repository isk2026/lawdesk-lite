@echo off
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
where python >nul 2>nul || (echo [ERROR] python not found in PATH. Install Python 3.10+ with "Add to PATH". & pause & exit /b 1)
if not exist config\settings.json python tools\setup.py offline
rem open browser 3 seconds after server starts
start "" /b cmd /c "ping -n 4 127.0.0.1 >nul & start "" http://localhost:8770"
python -m lite.server %*
echo.
echo Server stopped. Check the messages above.
pause
