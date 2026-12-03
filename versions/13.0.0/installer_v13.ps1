# Installe Transcript V13 dans .venv (ce dossier uniquement).
# Usage : Set-ExecutionPolicy -Scope Process Bypass ; .\installer_v13.ps1
param(
    [switch]$Cpu,        # PyTorch CPU seulement (pas de carte NVIDIA)
    [switch]$SansClassique
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Venv = Join-Path $Root ".venv"
$Python = Join-Path $Venv "Scripts\python.exe"

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Warning "FFmpeg est introuvable dans le PATH : il est indispensable (winget install Gyan.FFmpeg)."
}

if (-not (Test-Path -LiteralPath $Python)) {
    Write-Host "Creation de l'environnement Python 3.11..." -ForegroundColor Cyan
    py -3.11 -m venv $Venv
}

& $Python -m pip install --upgrade pip wheel

# Memes versions que l'environnement V11 qui fonctionne deja sur la RTX 3080.
if ($Cpu) {
    & $Python -m pip install "torch==2.10.0" "torchaudio==2.10.0"
} else {
    & $Python -m pip install "torch==2.10.0" "torchaudio==2.10.0" --index-url https://download.pytorch.org/whl/cu128
}

& $Python -m pip install -e "$Root[runtime,test]"
# Garde-fou : torchcodec et pyannote figes sur la combinaison validee avec torch 2.10.
& $Python -m pip install "torchcodec==0.10.0" "pyannote.audio==4.0.4"

if (-not $SansClassique) {
    # Methode V9.5 (repli). webrtcvad peut exiger des outils de compilation :
    # un echec ici n'empeche pas d'utiliser pyannote.
    try {
        & $Python -m pip install -e "$Root[classique]"
        if ($LASTEXITCODE -ne 0) { throw "pip" }
    } catch {
        Write-Warning "Methode de diarisation V9.5 non installee (resemblyzer). pyannote reste disponible."
    }
}

Write-Host ""
& $Python (Join-Path $Root "scripts\diagnostic_v13.py")
Write-Host ""
Write-Host "Installation terminee. Lancez lancer_v13.bat" -ForegroundColor Green
Write-Host "Premier lancement : Reglages > Intervenants > collez votre jeton Hugging Face pour telecharger pyannote."
