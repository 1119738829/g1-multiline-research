@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
echo ---- start.cmd ----
echo cwd = %CD%
echo py  = %~dp0.venv\Scripts\python.exe
echo.
"%~dp0.venv\Scripts\python.exe" -u "%~dp0oneclick.py" %*
echo.
echo ---- python exited %ERRORLEVEL% ----
pause
