# Build a one-folder Windows app: dist\NoDoubtScanner\NoDoubtScanner.exe
# and dist\NoDoubtScanner-win64.zip.
#
#   powershell -ExecutionPolicy Bypass -File .\build.ps1
#   powershell -ExecutionPolicy Bypass -File .\build.ps1 -InstallShortcut

[CmdletBinding()]
param(
    [switch]$InstallShortcut
)

$ErrorActionPreference = "Stop"
# A missing py launcher is a probe, not a failed build.
$PSNativeCommandUseErrorActionPreference = $false

$Root = $PSScriptRoot
if (-not $Root) {
    $Root = Split-Path -Parent $MyInvocation.MyCommand.Path
}
Set-Location -LiteralPath $Root

function Test-Python312 {
    param(
        [string]$Exe,
        [string[]]$Prefix
    )
    & $Exe @Prefix -c "import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)"
    return $LASTEXITCODE -eq 0
}

function Find-BasePython {
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py -and (Test-Python312 -Exe $py.Source -Prefix @("-3.12"))) {
        return @{ Exe = $py.Source; Prefix = @("-3.12") }
    }
    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python -and (Test-Python312 -Exe $python.Source -Prefix @())) {
        return @{ Exe = $python.Source; Prefix = @() }
    }
    throw "Python 3.12 was not found. Install Python 3.12, then run build.ps1 again."
}

function Assert-WindowedExecutable {
    param([string]$Path)
    $bytes = [System.IO.File]::ReadAllBytes($Path)
    if ($bytes.Length -lt 256 -or $bytes[0] -ne 0x4D -or $bytes[1] -ne 0x5A) {
        throw "$Path is not a Windows executable."
    }
    $pe = [BitConverter]::ToInt32($bytes, 0x3C)
    $magic = [BitConverter]::ToUInt16($bytes, $pe + 24)
    if ($magic -ne 0x20B) {
        throw "Expected a 64-bit PE32+ executable. Optional-header magic was 0x$($magic.ToString('X'))."
    }
    # IMAGE_OPTIONAL_HEADER64.Subsystem is at offset 68. 2 = Windows GUI, 3 = console.
    $subsystem = [BitConverter]::ToUInt16($bytes, $pe + 24 + 68)
    if ($subsystem -ne 2) {
        throw "NoDoubtScanner.exe subsystem is $subsystem. A windowed app uses subsystem 2 (GUI), not 3 (console)."
    }
}

$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) {
    $base = Find-BasePython
    Write-Host "Creating .venv with $($base.Exe)"
    & $base.Exe @($base.Prefix + @("-m", "venv", (Join-Path $Root ".venv")))
    if ($LASTEXITCODE -ne 0) {
        throw "Could not create .venv."
    }
}
if (-not (Test-Path -LiteralPath $venvPython)) {
    throw "The virtual environment is missing $venvPython."
}
if (-not (Test-Python312 -Exe $venvPython -Prefix @())) {
    throw "The existing .venv is not Python 3.12. Delete .venv and run build.ps1 again."
}

Write-Host "Installing requirements and PyInstaller"
& $venvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    throw "pip upgrade failed."
}
& $venvPython -m pip install -r (Join-Path $Root "requirements.txt") "pyinstaller==6.22.3"
if ($LASTEXITCODE -ne 0) {
    throw "Could not install requirements and PyInstaller."
}

function Resolve-BuildVersion {
    # Tags stamp vX.Y.Z. Pull requests (GITHUB_REF_NAME like 5/merge), branch
    # builds, and local builds stamp 0.0.0-dev or 0.0.0-dev+<short sha>.
    $stamp = & $venvPython -c "from nodoubt_scanner.version import resolve_build_version_from_environ; print(resolve_build_version_from_environ())"
    if ($LASTEXITCODE -ne 0) {
        throw "Could not resolve the build version."
    }
    return ("$stamp").Trim()
}

$distDir = Join-Path $Root "dist\NoDoubtScanner"
$zipPath = Join-Path $Root "dist\NoDoubtScanner-win64.zip"
if (Test-Path -LiteralPath $distDir) {
    Remove-Item -LiteralPath $distDir -Recurse -Force
}
if (Test-Path -LiteralPath $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}
$lone = Join-Path $Root "dist\NoDoubtScanner.exe"
if (Test-Path -LiteralPath $lone) {
    Remove-Item -LiteralPath $lone -Force
}

$versionFile = Join-Path $Root "nodoubt_scanner\_version.py"
$originalVersion = [System.IO.File]::ReadAllBytes($versionFile)
$resolvedVersion = Resolve-BuildVersion
Write-Host "Stamping version $resolvedVersion"
try {
    $env:NODOUBT_STAMP_VERSION = $resolvedVersion
    $env:NODOUBT_VERSION_FILE = $versionFile
    & $venvPython -c "import os; from pathlib import Path; from nodoubt_scanner.version import write_version_source; write_version_source(Path(os.environ['NODOUBT_VERSION_FILE']), os.environ['NODOUBT_STAMP_VERSION'])"
    if ($LASTEXITCODE -ne 0) {
        throw "Could not stamp _version.py."
    }

    Write-Host "Running PyInstaller"
    & $venvPython -m PyInstaller --noconfirm --clean (Join-Path $Root "NoDoubtScanner.spec")
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed."
    }
    & $venvPython -m PyInstaller --noconfirm --distpath (Join-Path $Root "dist") --workpath (Join-Path $Root "build\updater") (Join-Path $Root "updater.spec")
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller failed while building updater.exe."
    }
} finally {
    [System.IO.File]::WriteAllBytes($versionFile, $originalVersion)
    Remove-Item Env:\NODOUBT_STAMP_VERSION -ErrorAction SilentlyContinue
    Remove-Item Env:\NODOUBT_VERSION_FILE -ErrorAction SilentlyContinue
}

$exe = Join-Path $distDir "NoDoubtScanner.exe"
if (-not (Test-Path -LiteralPath $exe)) {
    Write-Host "dist layout:"
    if (Test-Path -LiteralPath (Join-Path $Root "dist")) {
        Get-ChildItem -LiteralPath (Join-Path $Root "dist") -Recurse -Depth 2 | ForEach-Object { $_.FullName }
    }
    throw "Build did not produce $exe."
}
$internal = Join-Path $distDir "_internal"
if (-not (Test-Path -LiteralPath $internal)) {
    Write-Host "Folder contents:"
    Get-ChildItem -LiteralPath $distDir | ForEach-Object { $_.Name }
    throw "One-folder build is missing _internal. Refusing a one-file layout."
}
if (Test-Path -LiteralPath $lone) {
    throw "Found dist\NoDoubtScanner.exe. This build must be the one-folder dist\NoDoubtScanner\ directory."
}
Assert-WindowedExecutable -Path $exe

$builtUpdater = Join-Path $Root "dist\updater.exe"
$updater = Join-Path $distDir "updater.exe"
if (-not (Test-Path -LiteralPath $builtUpdater)) {
    throw "Build did not produce $builtUpdater."
}
Move-Item -LiteralPath $builtUpdater -Destination $updater -Force
$updaterBytes = [System.IO.File]::ReadAllBytes($updater)
if ($updaterBytes.Length -lt 2 -or $updaterBytes[0] -ne 0x4D -or $updaterBytes[1] -ne 0x5A) {
    throw "$updater is not a Windows executable."
}
$utf8 = New-Object System.Text.UTF8Encoding $false
[System.IO.File]::WriteAllText((Join-Path $distDir "version.txt"), ($resolvedVersion + "`n"), $utf8)

$exeItem = Get-Item -LiteralPath $exe
Write-Host ("NoDoubtScanner.exe bytes={0}" -f $exeItem.Length)

if (-not (Get-Command tar.exe -ErrorAction SilentlyContinue)) {
    throw "tar.exe is required to create NoDoubtScanner-win64.zip."
}
Write-Host "Zipping $zipPath"
& tar.exe -a -c -f $zipPath -C (Join-Path $Root "dist") "NoDoubtScanner"
if ($LASTEXITCODE -ne 0) {
    throw "Could not create $zipPath."
}
if (-not (Test-Path -LiteralPath $zipPath)) {
    throw "Zip was not written to $zipPath."
}
$zipItem = Get-Item -LiteralPath $zipPath
Write-Host ("NoDoubtScanner-win64.zip bytes={0}" -f $zipItem.Length)
Write-Host "Built $exe"

if ($InstallShortcut) {
    & (Join-Path $Root "install-shortcut.ps1") -ExePath $exe
}
