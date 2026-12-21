@echo off
chcp 65001 >nul
setlocal EnableExtensions
title VideoTranscriber Studio
cd /d "%~dp0"

rem ---------------------------------------------------------------------------
rem  Find a Python to run the setup with. The setup itself creates the project
rem  venv and installs everything, so this file must not need any packages.
rem ---------------------------------------------------------------------------
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY goto :nopython

rem ---------------------------------------------------------------------------
rem  First run (or a broken venv): set up. Every later run skips straight past.
rem ---------------------------------------------------------------------------
if not exist ".venv\Scripts\python.exe" goto :setup
if not exist ".venv\.setup_ok" goto :setup
goto :launch

:setup
%PY% "scripts\bootstrap.py"
if errorlevel 1 goto :setupfailed
> ".venv\.setup_ok" echo ok

:launch
if not exist "frontend\dist\index.html" (
    echo Note: the studio interface is not built; the API still runs on http://127.0.0.1:8000
)
".venv\Scripts\python.exe" server.py
if errorlevel 1 goto :runfailed
goto :eof

:nopython
echo ============================================================
echo   Python was not found on this machine.
echo   Install Python 3.10 or newer from https://www.python.org/downloads/
echo   During installation tick "Add python.exe to PATH", then run this file again.
echo ============================================================
pause
exit /b 1

:setupfailed
echo ============================================================
echo   Setup did not finish. The reason is printed above.
echo   Fix it and run this file again; nothing was left half-installed.
echo ============================================================
pause
exit /b 1

:runfailed
echo ============================================================
echo   The studio stopped with an error. The reason is printed above.
echo ============================================================
pause
exit /b 1
