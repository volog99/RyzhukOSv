@echo off
setlocal
cd /d "%~dp0" || exit /b 1

python -m ryzhuk_os.server --open-browser
set "RYZ_EXIT=%ERRORLEVEL%"
if not "%RYZ_EXIT%"=="0" (
    echo.
    echo Ryzhuk OS si e' fermato. Controlla il messaggio qui sopra.
    pause
)
exit /b %RYZ_EXIT%
