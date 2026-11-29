@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if not exist config\settings.json python tools\setup.py offline
start "" http://localhost:8770
python -m lite.server %*
pause
