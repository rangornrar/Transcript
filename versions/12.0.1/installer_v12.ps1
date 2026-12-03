param(
    [switch]$IncludeOpenAI,
    [switch]$Dev
)

$ErrorActionPreference = "Stop"
$VersionRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path $VersionRoot ".venv\Scripts\python.exe"
$Constraints = Join-Path $VersionRoot "requirements-lock.txt"

if (-not (Test-Path -LiteralPath $VenvPython)) {
    py -3.11 -m venv (Join-Path $VersionRoot ".venv")
}

& $VenvPython -m pip install --upgrade pip
$Extras = if ($Dev) { "runtime,test,dev" } else { "runtime,test" }
& $VenvPython -m pip install -c $Constraints -e "$VersionRoot[$Extras]"
if ($IncludeOpenAI) {
    & $VenvPython -m pip install -c $Constraints -e "$VersionRoot[openai-compat]"
}

Write-Host "Transcript V12 est installé dans $VersionRoot\.venv" -ForegroundColor Green
Write-Host "Lancez lancer_v12.bat ou .\.venv\Scripts\python.exe run_v12.py"
