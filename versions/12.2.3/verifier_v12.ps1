param([switch]$RealAudio)

$ErrorActionPreference = "Stop"
$VersionRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $VersionRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Environnement V12 absent. Lancez installer_v12.ps1."
}

Push-Location $VersionRoot
try {
    & $Python -m pytest -q
    & $Python -c "from PySide6.QtWidgets import QApplication; from transcript_v12.presentation import MainWindow; app=QApplication([]); window=MainWindow(); window.show(); app.processEvents(); assert window.isVisible(); window.close(); print('SMOKE_UI_OK')"
    if ($RealAudio) {
        & $Python scripts\smoke_real_audio.py
        & $Python scripts\smoke_live_audio.py
        & $Python scripts\smoke_diarization.py
    }
} finally {
    Pop-Location
}
