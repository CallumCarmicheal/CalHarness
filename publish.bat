@echo off
rem Builds the page and packs CalHarness for others into release\CalHarness-<version>-<commit>.zip. The version is in web\package.json.
setlocal
cd /d "%~dp0"

set "PY="
set "PNPM="
where py >nul 2>nul && py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo This needs Python 3.11 or newer.
  goto failed
)
call :find_pnpm
if not defined PNPM (
  echo This needs pnpm to build the page, and neither pnpm nor Node was found. See https://pnpm.io/installation
  goto failed
)
echo Building with %PNPM%
where git >nul 2>nul || (
  echo This needs git to tell which plugins belong to CalHarness.
  goto failed
)

pushd web
call %PNPM% install --frozen-lockfile || (popd & goto failed)
call %PNPM% build || (popd & goto failed)
popd
%PY% scripts\publish.py || goto failed
if /i not "%~1"=="/q" pause
exit /b 0

rem PNPM becomes the command to call. A window can have an older PATH than the one that is saved, so the usual places are looked at too.
:find_pnpm
where pnpm >nul 2>nul && set "PNPM=pnpm" && exit /b
set "HOME_OF_PNPM="
for /f "tokens=2*" %%A in ('reg query HKCU\Environment /v PNPM_HOME 2^>nul') do set "HOME_OF_PNPM=%%B"
for %%D in ("%PNPM_HOME%" "%HOME_OF_PNPM%" "%LOCALAPPDATA%\pnpm" "%LOCALAPPDATA%\pnpm\bin" "%APPDATA%\npm" "%ProgramFiles%\nodejs" "%USERPROFILE%\scoop\shims" "%LOCALAPPDATA%\Volta\bin") do (
  for %%F in (pnpm.exe pnpm.cmd) do if not defined PNPM if exist "%%~D\%%F" set PNPM="%%~D\%%F"
)
if defined PNPM exit /b
where corepack >nul 2>nul && set "PNPM=corepack pnpm" && exit /b
where npx >nul 2>nul && set "PNPM=npx --yes pnpm"
exit /b

:failed
echo.
echo No release was made. The message above says why.
if /i not "%~1"=="/q" pause
exit /b 1
