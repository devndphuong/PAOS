@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m apps.paosctl app
timeout /t 5
