# Construit la distribution commerciale de Transcript V13 (dossier + installateur).
#
# Usage (PowerShell, depuis la racine de la V13, après installer_v13.ps1) :
#   Set-ExecutionPolicy -Scope Process Bypass
#   .\scripts\build_v13.ps1                         # FFmpeg LGPL téléchargé, pyannote copié depuis le poste
#   .\scripts\build_v13.ps1 -FfmpegZip C:\x\ffmpeg-lgpl-shared.zip
#   .\scripts\build_v13.ps1 -SansPyannote           # distribution sans le modèle (jeton HF demandé au client)
#   .\scripts\build_v13.ps1 -Installateur           # produit aussi le setup Inno Setup (iscc dans le PATH)
#   .\scripts\build_v13.ps1 -Signer -CertThumbprint ABCD...   # signature Authenticode (signtool dans le PATH)
param(
    [string]$FfmpegZip = "",
    [string]$FfmpegUrl = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-n8.1-latest-win64-lgpl-shared-8.1.zip",
    [string]$PyannoteSource = "",
    [switch]$SansPyannote,
    [switch]$Installateur,
    [switch]$Signer,
    [string]$CertThumbprint = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python)) { throw "Environnement absent : lancez d'abord .\installer_v13.ps1" }

function Etape($texte) { Write-Host "`n== $texte" -ForegroundColor Cyan }

# 1. FFmpeg LGPL « shared » (exe + DLL, requis aussi par torchcodec) -------------
Etape "FFmpeg LGPL"
$Vendor = Join-Path $Root "vendor\ffmpeg"
if (-not (Test-Path (Join-Path $Vendor "ffmpeg.exe"))) {
    $Temp = Join-Path $env:TEMP "transcript-ffmpeg"
    Remove-Item -Recurse -Force $Temp -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force $Temp | Out-Null
    if (-not $FfmpegZip) {
        $FfmpegZip = Join-Path $Temp "ffmpeg.zip"
        Write-Host "Téléchargement : $FfmpegUrl"
        Invoke-WebRequest -Uri $FfmpegUrl -OutFile $FfmpegZip
    }
    Expand-Archive -LiteralPath $FfmpegZip -DestinationPath $Temp -Force
    $Bin = Get-ChildItem -Path $Temp -Recurse -Filter ffmpeg.exe | Select-Object -First 1
    if (-not $Bin) { throw "ffmpeg.exe introuvable dans l'archive" }
    New-Item -ItemType Directory -Force $Vendor | Out-Null
    Copy-Item (Join-Path $Bin.DirectoryName "*") $Vendor -Recurse -Force
    $Racine = Split-Path -Parent $Bin.DirectoryName
    Get-ChildItem -Path $Racine -File | Where-Object { $_.Name -match "LICENSE|COPYING|README" } |
        Copy-Item -Destination $Vendor -Force
}
# Garde-fou juridique : refuser toute version GPL ou nonfree.
$Config = & (Join-Path $Vendor "ffmpeg.exe") -hide_banner -buildconf 2>&1 | Out-String
if ($Config -match "--enable-gpl" -or $Config -match "--enable-nonfree") {
    throw "Ce FFmpeg est compilé en GPL ou nonfree : utilisez une version LGPL (variante 'lgpl-shared')."
}
if (-not (Get-ChildItem $Vendor -Filter "avcodec-*.dll")) {
    throw "FFmpeg sans DLL : il faut la variante 'shared' (torchcodec en a besoin)."
}
Write-Host "FFmpeg LGPL vérifié : $Vendor" -ForegroundColor Green

# 2. Modèle pyannote community-1 (CC-BY-4.0, redistribuable avec attribution) ------
$ModelTarget = Join-Path $Root "models\pyannote\speaker-diarization-community-1"
if (-not $SansPyannote) {
    Etape "Modèle pyannote"
    if (-not $PyannoteSource) {
        $PyannoteSource = Join-Path $env:LOCALAPPDATA "TranscriptPro\models\pyannote\speaker-diarization-community-1"
    }
    if (-not (Test-Path (Join-Path $PyannoteSource "config.yaml"))) {
        throw "Modèle pyannote introuvable dans $PyannoteSource. Téléchargez-le une fois depuis l'app (Réglages > Intervenants) ou passez -PyannoteSource / -SansPyannote."
    }
    Remove-Item -Recurse -Force $ModelTarget -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force $ModelTarget | Out-Null
    Copy-Item (Join-Path $PyannoteSource "*") $ModelTarget -Recurse -Force
    Remove-Item -Recurse -Force (Join-Path $ModelTarget ".cache") -ErrorAction SilentlyContinue
    Write-Host "Modèle copié : $ModelTarget" -ForegroundColor Green
} else {
    Remove-Item -Recurse -Force $ModelTarget -ErrorAction SilentlyContinue
}

# 3. Inventaire des licences ------------------------------------------------------
Etape "Licences tierces"
& $Python scripts\generate_third_party_notices.py --ffmpeg-dir $Vendor
if ($LASTEXITCODE -ne 0) { throw "Échec de l'inventaire des licences" }

# 4. Tests puis PyInstaller -------------------------------------------------------
Etape "Tests"
& $Python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Les tests échouent : build interrompu" }

Etape "PyInstaller"
& $Python -m pip install --upgrade "pyinstaller>=6.10"
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
& $Python -m PyInstaller --noconfirm --clean packaging\transcript_v13.spec
if ($LASTEXITCODE -ne 0) { throw "Échec de PyInstaller" }
$Dist = Join-Path $Root "dist\Transcript"
Copy-Item THIRD_PARTY_NOTICES.md $Dist -Force
Copy-Item licenses (Join-Path $Dist "licenses") -Recurse -Force

# 5. Vérification hors ligne du résultat ------------------------------------------
Etape "Contrôle de la distribution"
foreach ($attendu in @("Transcript.exe", "_internal\ffmpeg\ffmpeg.exe", "THIRD_PARTY_NOTICES.md")) {
    if (-not (Test-Path (Join-Path $Dist $attendu))) { throw "Élément manquant dans la distribution : $attendu" }
}
if (-not $SansPyannote -and -not (Test-Path (Join-Path $Dist "_internal\models\pyannote\speaker-diarization-community-1\config.yaml"))) {
    throw "Modèle pyannote absent de la distribution"
}
$Taille = [math]::Round(((Get-ChildItem $Dist -Recurse | Measure-Object Length -Sum).Sum / 1GB), 2)
Write-Host "Distribution : $Dist ($Taille Go)" -ForegroundColor Green

# 6. Signature et installateur ----------------------------------------------------
if ($Signer) {
    Etape "Signature"
    if (-not $CertThumbprint) { throw "-CertThumbprint requis pour signer" }
    signtool sign /sha1 $CertThumbprint /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 (Join-Path $Dist "Transcript.exe")
}
if ($Installateur) {
    Etape "Installateur Inno Setup"
    $Version = (Select-String -Path (Join-Path $Root "pyproject.toml") -Pattern '^version\s*=\s*"([^"]+)"').Matches[0].Groups[1].Value
    iscc "/DAppVersion=$Version" packaging\transcript_v13.iss
    if ($LASTEXITCODE -ne 0) { throw "Échec d'Inno Setup" }
    if ($Signer) {
        Get-ChildItem dist\installer -Filter *.exe | ForEach-Object {
            signtool sign /sha1 $CertThumbprint /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 $_.FullName
        }
    }
}
Write-Host "`nTerminé." -ForegroundColor Green
