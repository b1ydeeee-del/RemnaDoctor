@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  set "PYTHON=python"
) else (
  set "PYTHON=py -3"
)
%PYTHON% -c "import sys; sys.exit(sys.version_info < (3,11))"
if errorlevel 1 (
  echo Install Python 3.11 or newer from python.org and enable PATH.
  pause
  exit /b 1
)
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8787/"
%PYTHON% -B doctor.py
pause
