<#
.SYNOPSIS
  Installs J.A.R.V.I.S. MARK OMEGA for the current user.

.DESCRIPTION
  Creates a local virtual environment (.venv) with Python 3.12, installs the core and optional
  dependencies, verifies the installation with the test suite, and creates shortcuts.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install.ps1
#>
param(
    [switch]$SkipOptional,
    [switch]$SkipTests,
    [switch]$NoShortcuts
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

function Find-Python312 {
    $candidates = @()
    try { $candidates += (& py -3.12 -c "import sys; print(sys.executable)" 2>$null) } catch {}
    $candidates += (Get-Command python -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
    $candidates += (Get-Command python3 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
    foreach ($candidate in $candidates) {
        if (-not $candidate -or -not (Test-Path $candidate)) { continue }
        $version = & $candidate -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($version -match "^3\.(1[0-9])$") {
            if ($version -match "^3\.(1[0-1])$") { continue }
            return $candidate
        }
    }
    return $null
}

Write-Host "== J.A.R.V.I.S. MARK OMEGA installer ==" -ForegroundColor Cyan
$python = Find-Python312
if (-not $python) {
    Write-Host "Python 3.12 or newer was not found. Install Python 3.12 from https://www.python.org/downloads/ (tick 'Add python.exe to PATH') and run this script again." -ForegroundColor Red
    exit 1
}
Write-Host "Using Python: $python ($(& $python --version))"

$venv = Join-Path $ProjectRoot ".venv"
$venvPython = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "Creating virtual environment in .venv ..."
    & $python -m venv $venv
}
if (-not (Test-Path $venvPython)) {
    Write-Host "Virtual environment creation failed." -ForegroundColor Red
    exit 1
}

Write-Host "Installing core dependencies..."
& $venvPython -m pip install --upgrade pip --quiet
& $venvPython -m pip install -r requirements.txt --quiet
if ($LASTEXITCODE -ne 0) { Write-Host "Core dependency installation failed." -ForegroundColor Red; exit 1 }

if (-not $SkipOptional) {
    Write-Host "Installing optional dependencies (OpenCV, faster-whisper, edge-tts, document readers)..."
    & $venvPython -m pip install -r requirements-optional.txt --quiet
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Some optional dependencies could not be installed. JARVIS still runs; those features will report that they are unavailable." -ForegroundColor Yellow
    }
}

if (-not $SkipTests) {
    Write-Host "Running the test suite..."
    $env:JARVIS_HOME = Join-Path $env:TEMP "jarvis_install_test"
    & $venvPython -m pytest -q -p no:cacheprovider
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Tests failed. Review the output above before launching JARVIS." -ForegroundColor Red
        exit 1
    }
}

if (-not $NoShortcuts) {
    Write-Host "Creating shortcuts..."
    $shell = New-Object -ComObject WScript.Shell
    $pythonw = Join-Path $venv "Scripts\pythonw.exe"
    $launcher = Join-Path $ProjectRoot "run_jarvis.pyw"

    $desktop = [Environment]::GetFolderPath("Desktop")
    $shortcut = $shell.CreateShortcut((Join-Path $desktop "JARVIS MARK OMEGA.lnk"))
    $shortcut.TargetPath = $pythonw
    $shortcut.Arguments = "`"$launcher`""
    $shortcut.WorkingDirectory = $ProjectRoot
    $shortcut.IconLocation = "$pythonw,0"
    $shortcut.Description = "J.A.R.V.I.S. MARK OMEGA"
    $shortcut.Save()

    $startMenu = Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs"
    $shortcut2 = $shell.CreateShortcut((Join-Path $startMenu "JARVIS MARK OMEGA.lnk"))
    $shortcut2.TargetPath = $pythonw
    $shortcut2.Arguments = "`"$launcher`""
    $shortcut2.WorkingDirectory = $ProjectRoot
    $shortcut2.IconLocation = "$pythonw,0"
    $shortcut2.Description = "J.A.R.V.I.S. MARK OMEGA"
    $shortcut2.Save()

    Write-Host "Added Start Menu shortcut (Desktop shortcut is optional). To start JARVIS automatically at sign-in, enable it in Settings > System & Appearance > Windows startup."
}

Write-Host ""
Write-Host "Installation complete." -ForegroundColor Green
Write-Host "Start JARVIS with:  .venv\Scripts\pythonw.exe run_jarvis.pyw    (or run scripts\run.ps1)"
