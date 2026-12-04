@echo off
setlocal EnableExtensions
cd /d "%~dp0"
chcp 65001 >nul 2>&1
if not exist "%~dp0logs" mkdir "%~dp0logs" >nul 2>&1
set "OUT=%~dp0logs\diag.txt"
call :collect > "%OUT%" 2>&1
echo.
echo   diag written to:
echo   %OUT%
echo.
start "" notepad "%OUT%"
pause
exit /b 0

:collect
echo ===== DIAG =====
echo cwd: %CD%
echo.
echo --- user ---
whoami
echo.
echo --- folder ---
dir /b "%~dp0"
echo.
echo --- venv python ---
if exist "%~dp0.venv\Scripts\python.exe" (
  "%~dp0.venv\Scripts\python.exe" -V
  "%~dp0.venv\Scripts\python.exe" -c "import frida,sys;print(str(frida.__version__));print(sys.executable)"
) else (
  echo .venv python MISSING
)
echo.
echo --- system python ---
where python.exe
echo.
echo --- adb ---
where adb.exe
adb version
adb devices
echo.
echo --- bat.log ---
type "%~dp0logs\bat.log"
echo.
echo --- run logs (newest first) ---
dir /b /o-d "%~dp0logs\run-*.log"
exit /b 0
