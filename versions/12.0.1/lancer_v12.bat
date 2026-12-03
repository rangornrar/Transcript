@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_EXE="
if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=.venv\Scripts\python.exe"
if not defined PYTHON_EXE (
  where py >nul 2>&1
  if not errorlevel 1 set "PYTHON_EXE=py -3.11"
)

if not defined PYTHON_EXE (
  echo Python 3.11 est introuvable.
  echo Consultez README.md pour creer l'environnement V12.
  pause
  exit /b 1
)

%PYTHON_EXE% run_v12.py
if errorlevel 1 (
  echo.
  echo Transcript V12 s'est arrete avec une erreur.
  pause
)
endlocal
