@echo off
setlocal EnableExtensions
rem ==============================================================
rem  Launcher with step markers. ASCII only.
rem  Every stage is echoed to screen AND appended to logs\bat.log,
rem  so a silent window still tells us where it stopped.
rem ==============================================================

set "LOGDIR=%~dp0logs"
if not exist "%LOGDIR%" mkdir "%LOGDIR%" >nul 2>&1
set "BATLOG=%LOGDIR%\bat.log"
echo. >> "%BATLOG%"
echo ===== %DATE% %TIME% ===== >> "%BATLOG%"

echo   [1/5] enter folder
call :mark "1 cd start: %CD%"
cd /d "%~dp0"
if errorlevel 1 goto :bad_cd
call :mark "2 cd ok: %CD%"

echo   [2/5] set code page
chcp 65001 >nul 2>&1
call :mark "3 chcp done"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"

echo   [3/5] locate python
set "PYEXE="
if exist "%~dp0.venv\Scripts\python.exe" set "PYEXE=%~dp0.venv\Scripts\python.exe"
if not defined PYEXE for /f "delims=" %%I in ('where python.exe 2^>nul') do if not defined PYEXE set "PYEXE=%%I"
if not defined PYEXE goto :no_python
call :mark "4 python: %PYEXE%"
echo        %PYEXE%

echo   [4/5] python version check
"%PYEXE%" -c "import sys;sys.exit(0 if sys.version_info>=(3,9) else 1)" >> "%BATLOG%" 2>&1
if errorlevel 1 goto :bad_python
call :mark "5 python version ok"

echo   [5/5] start menu
call :mark "6 launching oneclick.py"
"%PYEXE%" -u "%~dp0oneclick.py" %*
set "RC=%ERRORLEVEL%"
call :mark "7 python exited rc=%RC%"

echo.
if not "%RC%"=="0" (
  echo   [X] python exited with code %RC%
  echo       see %LOGDIR%
)
pause
exit /b %RC%

:mark
echo %~1 >> "%BATLOG%"
goto :eof

:bad_cd
echo.
echo   [X] cannot enter folder: %~dp0
echo       if this path has special characters, move the folder to D:\ or E:\ root
call :mark "ERROR cd failed"
pause
exit /b 1

:no_python
echo.
echo   [X] python.exe not found.
echo       create the venv once:
echo         python -m venv .venv
echo         .venv\Scripts\python.exe -m pip install "frida^>=16,^<17"
call :mark "ERROR python not found"
pause
exit /b 1

:bad_python
echo.
echo   [X] python is older than 3.9 or broken:
"%PYEXE%" -V
call :mark "ERROR python too old / broken"
pause
exit /b 1
