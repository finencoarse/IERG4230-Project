@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Smart Ladder - PC bridge

rem ---------------------------------------------------------------------
rem  Double-click this file. On the first run it downloads a private copy
rem  of Python (no system install, no admin rights) plus pyserial, then
rem  starts the dashboard server and opens your browser.
rem
rem  Optional arguments, e.g.  SmartLadder.bat --com COM5
rem    --com COMx     force a serial port   (default: auto-detect)
rem    --port 9000    change the web port   (default: 8766)
rem    --no-serial    demo data only, no board needed
rem ---------------------------------------------------------------------

set "PYDIR=%~dp0python"
set "PY=%PYDIR%\python.exe"
set "PYVER=3.11.9"
set "PYZIP=python-%PYVER%-embed-amd64.zip"
set "PYURL=https://www.python.org/ftp/python/%PYVER%/%PYZIP%"
rem pyserial ships as a .whl, which is just a zip; Expand-Archive needs .zip
set "SERZIP=pyserial.zip"
set "SERURL=https://files.pythonhosted.org/packages/07/bc/587a445451b253b285629263eb51c2d8e9bcea4fc97826266d186f96f558/pyserial-3.5-py2.py3-none-any.whl"
set "SRVURL=https://raw.githubusercontent.com/finencoarse/IERG4230-Project/feature/event-log/tools/pc_server/ladder_server.py"

echo ============================================================
echo    Smart Ladder - PC bridge        (Python not required)
echo ============================================================
echo.

if exist "%PY%" goto have_python

echo [1/3] Downloading a private Python %PYVER% (about 11 MB, once only)...
call :download "%PYURL%" "%PYZIP%"
if errorlevel 1 goto fail
if not exist "%PYDIR%" mkdir "%PYDIR%"
call :unzip "%PYZIP%" "%PYDIR%"
if errorlevel 1 goto fail
del /q "%PYZIP%" 2>nul

echo [2/3] Adding pyserial (USB serial support)...
call :download "%SERURL%" "%SERZIP%"
if errorlevel 1 goto fail
call :unzip "%SERZIP%" "%PYDIR%"
if errorlevel 1 goto fail
del /q "%SERZIP%" 2>nul
echo       ready.
echo.

:have_python
if not exist "ladder_server.py" (
  echo [3/3] Downloading the server script...
  call :download "%SRVURL%" "ladder_server.py"
  if errorlevel 1 goto fail
)

echo Starting - close this window to stop the server.
echo.
"%PY%" ladder_server.py %*
echo.
echo Server stopped.
pause
exit /b 0

rem ---------------------------------------------------------------------
:unzip
rem PowerShell Expand-Archive is the only zip extractor guaranteed on Windows
rem (tar.exe may be the MSYS/GNU build, which cannot read .zip or .whl files).
powershell -NoProfile -Command "try { Expand-Archive -Force -LiteralPath '%~1' -DestinationPath '%~2' } catch { exit 1 }"
if errorlevel 1 exit /b 1
exit /b 0

rem ---------------------------------------------------------------------
:download
where curl.exe >nul 2>nul
if errorlevel 1 goto download_ps
curl.exe -L --fail -o "%~2" "%~1"
if errorlevel 1 exit /b 1
exit /b 0

:download_ps
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -Uri '%~1' -OutFile '%~2' } catch { exit 1 }"
if errorlevel 1 exit /b 1
exit /b 0

:fail
echo.
echo *** Download failed. Check the internet connection and run this file again. ***
echo     If the PC is offline, copy the folder "python" next to this file
echo     from a machine where it already worked.
echo.
pause
exit /b 1
