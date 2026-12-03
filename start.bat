@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.11+ with the Python launcher, then try again.
  pause
  exit /b 1
)
py -3 -c "import sys; assert sys.version_info >= (3,11), 'Python 3.11+ required'"
if errorlevel 1 goto :fail
if not exist .venv py -3 -m venv .venv
if errorlevel 1 goto :fail
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto :fail
if not exist .env copy .env.example .env >nul
echo Local server starting (default port 8000; APP_PORT in .env) -- stop with Ctrl+C
.venv\Scripts\python.exe run.py
if errorlevel 1 goto :fail
exit /b 0
:fail
echo Startup failed. Check the error above.
pause
exit /b 1
