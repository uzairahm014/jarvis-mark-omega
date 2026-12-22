# Starts J.A.R.V.I.S. MARK OMEGA with the local virtual environment.
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$launcher = Join-Path $ProjectRoot "run_jarvis.pyw"
if (-not (Test-Path $python)) {
    Write-Host "Virtual environment not found. Run scripts\install.ps1 first." -ForegroundColor Red
    exit 1
}
Start-Process -FilePath $python -ArgumentList "`"$launcher`"" -WorkingDirectory $ProjectRoot
Write-Host "J.A.R.V.I.S. is starting..."
