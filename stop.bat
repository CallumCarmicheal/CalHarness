@echo off
rem Stops the CalHarness of this folder. One that was started from another folder goes on.
title Stop CalHarness
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo CalHarness is not running. It was never started from this folder.
  goto done
)
call "%~dp0bin\calharness.bat" stop %*
if errorlevel 1 (
  pause
  exit /b 1
)
:done
rem Long enough to read it.
timeout /t 3 >nul 2>nul
exit /b 0
