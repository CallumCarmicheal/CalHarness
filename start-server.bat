@echo off
rem The server of CalHarness in this window, with what it says. Closing the window ends it.
title CalHarness
call "%~dp0bin\calharness.bat" start
if not errorlevel 1 exit /b 0
pause
exit /b 1
