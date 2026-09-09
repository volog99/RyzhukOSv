@echo off
setlocal
rem AgentHub: la plancia degli agenti. Solo libreria standard di Python.
cd /d "%~dp0"

set "PORT=%AGENTHUB_PORT%"
if "%PORT%"=="" set "PORT=8801"

echo AgentHub su http://localhost:%PORT%
start "" "http://localhost:%PORT%"
python -m agenthub.server
endlocal
