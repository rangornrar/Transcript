$ErrorActionPreference = "Stop"

param(
    [ValidateSet("cu126", "cu128", "cu130")]
    [string]$CudaFlavor = "cu128"
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonPath = Join-Path $scriptDir "venv\Scripts\python.exe"
$torchVersion = "2.10.0"
$torchaudioVersion = "2.10.0"
$numpySpec = "numpy<2.4,>=1.22"
$indexUrl = "https://download.pytorch.org/whl/$CudaFlavor"

if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw "Python introuvable dans le venv: $pythonPath"
}

Write-Host "Bascule du venv vers PyTorch CUDA..."
Write-Host "Python: $pythonPath"
Write-Host "Index PyTorch: $indexUrl"
Write-Host "torch=$torchVersion / torchaudio=$torchaudioVersion"
Write-Host "numpy constraint: $numpySpec"

# On garde torch/torchaudio strictement alignes pour rester compatibles
# avec pyannote.audio et OpenAI Whisper local dans ce projet.
& $pythonPath -m pip install `
    --upgrade `
    --force-reinstall `
    "torch==$torchVersion" `
    "torchaudio==$torchaudioVersion" `
    --index-url $indexUrl

# Certaines combinaisons de dependances remontent numpy trop haut pour numba.
# On repasse ensuite sur une version compatible avec la pile audio locale.
& $pythonPath -m pip install `
    --upgrade `
    --force-reinstall `
    $numpySpec

Write-Host ""
Write-Host "Verification runtime..."
& $pythonPath -c @"
import torch
print(f"torch={torch.__version__}")
print(f"torch.version.cuda={torch.version.cuda}")
print(f"torch.cuda.is_available={torch.cuda.is_available()}")
if torch.cuda.is_available():
    print(f"cuda.device_count={torch.cuda.device_count()}")
    print(f"cuda.device_name={torch.cuda.get_device_name(0)}")
"@

Write-Host ""
Write-Host "Verification dependances audio..."
& $pythonPath -m pip check

Write-Host ""
Write-Host "Si torch.cuda.is_available=True, OpenAI Whisper (Local) pourra utiliser le GPU."
