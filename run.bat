@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo    Starting NABIH (نبيه) AI Assistant & Agent
echo    Open: http://localhost:8000
echo ============================================
python server.py
pause
