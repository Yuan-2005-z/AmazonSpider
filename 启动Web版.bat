@echo off
cd /d "%~dp0"
set "PY=C:\Users\yuan\.venvs\scrapling\Scripts\python.exe"
if exist "%PY%" (
  "%PY%" "%~dp0web_main.py"
) else (
  echo [WARN] scrapling venv not found, fallback to system Python...
  python "%~dp0web_main.py"
)
echo.
echo Server stopped. Press any key to close.
pause >nul
