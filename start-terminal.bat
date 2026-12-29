@echo off
rem CalHarness in the terminal.
title CalHarness
call "%~dp0calharness.bat" %*
if not errorlevel 1 exit /b 0
pause
exit /b 1
