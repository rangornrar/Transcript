@echo off
setlocal

set "SCRIPT_DIR=%~dp0"
set "PYTHON_EXE=%SCRIPT_DIR%venv\Scripts\python.exe"
set "APP_FILE=%SCRIPT_DIR%transcript_pro_v9_3.py"

if not exist "%PYTHON_EXE%" (
    echo Python du venv introuvable:
    echo %PYTHON_EXE%
    pause
    exit /b 1
)

if not exist "%APP_FILE%" (
    echo Fichier application introuvable:
    echo %APP_FILE%
    pause
    exit /b 1
)

"%PYTHON_EXE%" "%APP_FILE%"
exit /b %ERRORLEVEL%
