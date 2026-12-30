<#
.SYNOPSIS
  Builds a standalone Windows application folder with PyInstaller.

.DESCRIPTION
  Creates dist\JARVIS-MARK-OMEGA\JARVIS-MARK-OMEGA.exe. The build is a folder
  (not a single file) because Qt WebEngine needs its resource files next to the exe.

  The built exe is checked twice before the script reports success:
    1. The plugin worker mode is called directly (proves bundled Python + plugin isolation work).
    2. The app is started with the off-screen Qt platform for a few seconds (proves the GUI starts).

  Optional: if Inno Setup 6 is installed (ISCC.exe on PATH), pass -Installer to also
  compile installer\JARVIS-MARK-OMEGA-Setup.iss into a setup executable.
#>
param(
    [switch]$Installer
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot
$python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    # CI (GitHub Actions) uses the Python installed by setup-python instead of a local .venv.
    $python = (Get-Command python -ErrorAction SilentlyContinue | Select-Object -First 1).Source
}
if (-not $python) {
    Write-Host "Run scripts\install.ps1 first (Python 3.12 with the requirements is needed)." -ForegroundColor Red
    exit 1
}

& $python -m pip install --quiet "pyinstaller>=6.6"
if ($LASTEXITCODE -ne 0) { Write-Host "Could not install PyInstaller." -ForegroundColor Red; exit 1 }

$examples = Join-Path $ProjectRoot "plugins_examples"
$web = Join-Path $ProjectRoot "mobile\web"

$argsList = @(
    "--noconfirm", "--clean", "--windowed",
    "--name", "JARVIS-MARK-OMEGA",
    "--add-data", "$examples;plugins_examples",
    "--add-data", "$web;mobile/web",
    "--hidden-import", "PySide6.QtWebChannel",
    "--collect-all", "uvicorn",
    "--collect-all", "qrcode",
    "--collect-all", "MetaTrader5",
    "run_jarvis.pyw"
)

Write-Host "Building with PyInstaller..." -ForegroundColor Cyan
& $python -m PyInstaller @argsList
if ($LASTEXITCODE -ne 0) { Write-Host "PyInstaller build failed." -ForegroundColor Red; exit 1 }

$distRoot = Join-Path $ProjectRoot "dist\JARVIS-MARK-OMEGA"
$exe = Join-Path $distRoot "JARVIS-MARK-OMEGA.exe"
if (-not (Test-Path $exe)) { Write-Host "Build finished but $exe is missing." -ForegroundColor Red; exit 1 }

Write-Host "Checking the plugin worker mode of the built exe..."
$workerOut = Join-Path $env:TEMP "jarvis_worker_check.txt"
$workerErr = Join-Path $env:TEMP "jarvis_worker_check.err.txt"
$pluginDir = Join-Path $ProjectRoot "plugins_examples\hello_world"
$proc = Start-Process -FilePath $exe -ArgumentList @("--plugin-worker", "`"$pluginDir`"", "'{`"name`":`"BuildCheck`"}'") -Wait -PassThru -NoNewWindow -RedirectStandardOutput $workerOut -RedirectStandardError $workerErr
$workerText = (Get-Content $workerOut -Raw -ErrorAction SilentlyContinue)
if ($workerText -notmatch '"ok":\s*true') {
    Write-Host "Plugin worker check failed. Output: $workerText" -ForegroundColor Red
    Write-Host (Get-Content $workerErr -Raw -ErrorAction SilentlyContinue)
    exit 1
}
Write-Host "Plugin worker check passed: $($workerText.Trim())" -ForegroundColor Green

Write-Host "Checking that the built app starts (off-screen, 8 seconds)..."
$logOut = Join-Path $env:TEMP "jarvis_exe_check.log"
$logErr = Join-Path $env:TEMP "jarvis_exe_check.err.log"
$env:QT_QPA_PLATFORM = "offscreen"
$env:JARVIS_HOME = Join-Path $env:TEMP "jarvis_exe_check_home"
$app = Start-Process -FilePath $exe -PassThru -RedirectStandardOutput $logOut -RedirectStandardError $logErr
Start-Sleep -Seconds 8
if ($app.HasExited) {
    Write-Host "The built app exited early (code $($app.ExitCode)). Log:" -ForegroundColor Red
    Write-Host (Get-Content $logErr -Raw -ErrorAction SilentlyContinue)
    Write-Host (Get-Content $logOut -Raw -ErrorAction SilentlyContinue)
    exit 1
}
& taskkill /PID $($app.Id) /T /F 2>$null | Out-Null
Start-Sleep -Seconds 1
Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
Remove-Item Env:JARVIS_HOME -ErrorAction SilentlyContinue
$checkErr = (Get-Content $logErr -Raw -ErrorAction SilentlyContinue)
if ($checkErr -match "Traceback") {
    Write-Host "The built app logged a traceback:" -ForegroundColor Red
    Write-Host $checkErr
    exit 1
}
Write-Host "Startup check passed: the app stayed running for 8 seconds." -ForegroundColor Green

Write-Host "Built: $exe" -ForegroundColor Green

if ($Installer) {
    $iscc = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    if (-not $iscc) {
        $candidates = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe")
        $iscc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    }
    if (-not $iscc) {
        Write-Host "Inno Setup 6 was not found. Install it from https://jrsoftware.org/isdl.php and run: ISCC.exe installer\JARVIS-MARK-OMEGA-Setup.iss" -ForegroundColor Yellow
        exit 0
    }
    Write-Host "Compiling installer..." -ForegroundColor Cyan
    & $iscc (Join-Path $ProjectRoot "installer\JARVIS-MARK-OMEGA-Setup.iss")
    if ($LASTEXITCODE -ne 0) { Write-Host "Installer compilation failed." -ForegroundColor Red; exit 1 }
    Write-Host "Installer written to installer\Output\" -ForegroundColor Green
}
