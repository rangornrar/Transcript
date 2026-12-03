@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo L'environnement V13 n'est pas installe.
  echo Ouvrez PowerShell dans ce dossier et lancez :  .\installer_v13.ps1
  pause
  exit /b 1
)

".venv\Scripts\python.exe" run_v13.py
if errorlevel 1 (
  echo.
  echo Transcript V13 s'est arrete avec une erreur.
  pause
)
endlocal
