@echo off
title VideoTranscriber Studio
cd /d "%~dp0"

echo ===================================================
echo   VideoTranscriber Pro Studio - Launching...
echo   Local GPU-Accelerated Speech-to-Text Studio
echo ===================================================
echo.

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" server.py
) else (
    python server.py
)

pause
