@echo off
rem CalHarness in the terminal. "calharness ask ..." asks one question.
setlocal
set "HERE=%~dp0"
if not exist "%HERE%.venv\Scripts\python.exe" (
  echo Run start.bat once first. It sets CalHarness up. 1>&2
  exit /b 1
)
fc /b "%HERE%requirements.txt" "%HERE%.venv\installed.txt" >nul 2>nul
if errorlevel 1 (
  "%HERE%.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "%HERE%requirements.txt" 1>&2 || exit /b 1
  copy /y "%HERE%requirements.txt" "%HERE%.venv\installed.txt" >nul
)
set "PYTHONPATH=%HERE%;%PYTHONPATH%"
"%HERE%.venv\Scripts\python.exe" -m tui %*
exit /b %errorlevel%
