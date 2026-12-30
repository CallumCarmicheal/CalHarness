@echo off
rem The server of CalHarness in this window, with what it says. Closing the window ends it.
title CalHarness
rem In brackets, so that cmd has read all of it before an update can put another file here.
(
  call "%~dp0bin\calharness.bat" serve
  if not errorlevel 1 exit /b 0
  pause
  exit /b 1
)
