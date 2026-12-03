$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$wheelDir = Join-Path $scriptDir "offline_wheels_diarization"
$requirementsPath = Join-Path $scriptDir "requirements_v9_3_diarization_local.txt"
$pythonPath = Join-Path $scriptDir "venv\\Scripts\\python.exe"

if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw "Python introuvable dans le venv: $pythonPath"
}

if (-not (Test-Path -LiteralPath $wheelDir)) {
    throw "Dossier de wheels local introuvable: $wheelDir"
}

if (-not (Test-Path -LiteralPath $requirementsPath)) {
    throw "Fichier de dependances introuvable: $requirementsPath"
}

& $pythonPath -m pip install `
    --no-index `
    --find-links $wheelDir `
    --no-deps `
    -r $requirementsPath

Write-Host "Installation locale de la diarisation terminee."
