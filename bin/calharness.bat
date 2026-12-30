@echo off
rem CalHarness as a command. Alone it opens the terminal, and "calharness --help" says what else there is. With this folder in PATH it works from everywhere.
rem It also sets up what is missing. What it says about that goes to the error output, as "calharness ask" can be used in a pipe.
setlocal
for %%i in ("%~dp0..") do set "HERE=%%~fi\"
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
rem All in one line: an update can put another file here meanwhile, and cmd would read on in that one.
rem -P: not what is called "tui" in the folder at hand, which can be another CalHarness.
set "PYTHONPATH=%HERE%;%PYTHONPATH%"
"%HERE%.venv\Scripts\python.exe" -P -m tui %* && exit /b 0 || exit /b 1
