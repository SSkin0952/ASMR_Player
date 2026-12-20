param(
    [string]$Python = "python",
    [switch]$WithTranslator,
    [switch]$WithSpeech
)
$ErrorActionPreference = "Stop"
$projectRoot = $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    & $Python -c "import sys,struct; assert (3,10) <= sys.version_info[:2] < (3,13) and struct.calcsize('P')==8, 'Use 64-bit Python 3.10-3.12'"
    if ($LASTEXITCODE -ne 0) { throw "A compatible 64-bit Python interpreter is required." }
    if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
        & $Python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment." }
    }
    $venvPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
    & $venvPython -m pip install --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
    if ($WithSpeech) {
        & $venvPython -m pip install --disable-pip-version-check faster-whisper==1.2.1
        if ($LASTEXITCODE -ne 0) { throw "Speech recognition installation failed." }
    }
    if ($WithTranslator) {
        & $venvPython scripts/install_luna.py
        if ($LASTEXITCODE -ne 0) { throw "Optional LunaTranslator installation failed." }
    }
    Write-Host "Setup complete. Run start.cmd or .venv\Scripts\python.exe run.py"
} finally { Pop-Location }
