@echo off
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src;%PYTHONPATH%"
set "PYTHON_EXE="
if exist "venv\Scripts\python.exe" (
  set "PYTHON_EXE=venv\Scripts\python.exe"
) else if exist ".venv\Scripts\python.exe" (
  set "PYTHON_EXE=.venv\Scripts\python.exe"
) else (
  where py >nul 2>&1
  if not errorlevel 1 set "PYTHON_EXE=py -3"
)

if not defined PYTHON_EXE (
  echo Python 3 est introuvable.
  echo Installez Python ou creez un environnement avec :
  echo py -3 -m venv .venv
  pause
  exit /b 1
)

echo Lancement de Transcript V11.0.0...
%PYTHON_EXE% run_v10.py
if errorlevel 1 (
  echo.
  echo Transcript V11 s'est arretee avec une erreur.
  echo Consultez le message ci-dessus pour le diagnostic.
  pause
)
