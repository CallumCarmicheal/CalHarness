@echo off
rem CalHarness in the browser. It goes on without a window: "calharness stop" ends it.
title CalHarness
call "%~dp0calharness.bat" serve
if not errorlevel 1 exit /b 0
echo.
echo CalHarness could not start. The message above says why.
pause
exit /b 1
