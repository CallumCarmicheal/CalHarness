@echo off
setlocal
cd /d "%~dp0"
title CalHarness

set "PY="
where py >nul 2>nul && py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=python"
)
if not exist ".venv\Scripts\python.exe" if not defined PY (
  echo CalHarness needs Python 3.11 or newer, and it was not found.
  echo Install it from https://www.python.org/downloads/ and run start.bat again.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Setting up for the first time. This takes about a minute.
  %PY% -m venv .venv || goto failed
)
fc /b requirements.txt ".venv\installed.txt" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto failed
  copy /y requirements.txt ".venv\installed.txt" >nul
)
rem Not in a release, which has the page in it. The restart in the app does not come by here.
if exist "web\src" (
  ".venv\Scripts\python.exe" scripts\build_page.py || goto failed
)
".venv\Scripts\python.exe" -m server --open
if errorlevel 1 goto failed
exit /b 0

:failed
echo.
echo CalHarness could not start. The message above says why.
pause
exit /b 1
