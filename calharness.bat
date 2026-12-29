@echo off
rem CalHarness as a command. Alone it opens the terminal, "calharness serve" the page, and "calharness -h" shows the rest.
rem It also sets up what is missing. What it says about that goes to the error output, as "calharness ask" can be used in a pipe.
setlocal
set "HERE=%~dp0"
if exist "%HERE%.venv\Scripts\python.exe" goto ready

set "PY="
where py >nul 2>nul && py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo CalHarness needs Python 3.11 or newer, and it was not found. 1>&2
  echo Install it from https://www.python.org/downloads/ and try again. 1>&2
  exit /b 1
)
echo Setting up for the first time. This takes about a minute. 1>&2
%PY% -m venv "%HERE%.venv" 1>&2 || exit /b 1

:ready
fc /b "%HERE%requirements.txt" "%HERE%.venv\installed.txt" >nul 2>nul
if errorlevel 1 (
  "%HERE%.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "%HERE%requirements.txt" 1>&2 || exit /b 1
  copy /y "%HERE%requirements.txt" "%HERE%.venv\installed.txt" >nul
)
if "%~1"=="start" goto run
if "%~1"=="serve" goto run
if "%~1"=="stop" goto run
fc /b "%HERE%requirements-tui.txt" "%HERE%.venv\installed-tui.txt" >nul 2>nul
if errorlevel 1 (
  echo Getting what the terminal needs, once ... 1>&2
  "%HERE%.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "%HERE%requirements-tui.txt" 1>&2 || exit /b 1
  copy /y "%HERE%requirements-tui.txt" "%HERE%.venv\installed-tui.txt" >nul
)
rem Draws live HTML in the terminal. Not made for every computer, so it is tried once and may be missing.
fc /b "%HERE%requirements-live.txt" "%HERE%.venv\installed-live.txt" >nul 2>nul
if errorlevel 1 if exist "%HERE%requirements-live.txt" (
  echo Getting what draws live HTML in the terminal, once ... 1>&2
  "%HERE%.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --only-binary :all: -r "%HERE%requirements-live.txt" >nul 2>nul || echo It is not there for this computer. Such blocks stay code. 1>&2
  copy /y "%HERE%requirements-live.txt" "%HERE%.venv\installed-live.txt" >nul
)

:run
rem -P: not what is called "tui" in the folder at hand, which can be another CalHarness.
set "PYTHONPATH=%HERE%;%PYTHONPATH%"
"%HERE%.venv\Scripts\python.exe" -P -m tui %*
exit /b %errorlevel%
