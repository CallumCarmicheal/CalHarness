@echo off
rem Builds the page and packs CalHarness for others into release\CalHarness-<version>-<commit>.zip. The version is in web\package.json.
setlocal
cd /d "%~dp0"

set "PY="
where py >nul 2>nul && py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo This needs Python 3.11 or newer.
  goto failed
)
where git >nul 2>nul || (
  echo This needs git to tell which plugins belong to CalHarness.
  goto failed
)

%PY% scripts\build_page.py --strict || goto failed
%PY% scripts\publish.py || goto failed
if /i not "%~1"=="/q" pause
exit /b 0

:failed
echo.
echo No release was made. The message above says why.
if /i not "%~1"=="/q" pause
exit /b 1
