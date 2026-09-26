@echo off
setlocal
rem Ryzhuk OS: la plancia degli agenti. Solo libreria standard di Python.
cd /d "%~dp0"

set "PORT=%RYZHUK_OS_PORT%"
if "%PORT%"=="" set "PORT=8801"

echo Ryzhuk OS su http://localhost:%PORT%
start "" "http://localhost:%PORT%"
python -m ryzhuk_os.server
endlocal
