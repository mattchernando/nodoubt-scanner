# Install NoDoubt Scanner for the current user and create its Start menu shortcut.
# No administrator rights. The app folder is copied to
# %LOCALAPPDATA%\Programs\NoDoubtScanner and the shortcut points there.
# User data in %LOCALAPPDATA%\NoDoubtScanner is not touched.
#
#   powershell -ExecutionPolicy Bypass -File .\install-shortcut.ps1 -ExePath .\dist\NoDoubtScanner\NoDoubtScanner.exe
#   powershell -ExecutionPolicy Bypass -File .\install-shortcut.ps1 -Remove

[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$ExePath = "",
    [switch]$Remove
)

$ErrorActionPreference = "Stop"

if ($env:OS -ne "Windows_NT") {
    throw "install-shortcut.ps1 runs on Windows."
}
if (-not $env:APPDATA) {
    throw "APPDATA is not set, so the current user's Start menu cannot be found."
}

$programs = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
$linkPath = Join-Path $programs "NoDoubt Scanner.lnk"

if ($Remove) {
    if (Test-Path -LiteralPath $linkPath) {
        Remove-Item -LiteralPath $linkPath -Force
        Write-Host "Removed $linkPath"
    } else {
        Write-Host "No shortcut at $linkPath"
    }
    return
}

if (-not $ExePath) {
    $scriptRoot = $PSScriptRoot
    if (-not $scriptRoot) {
        $scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
    }
    $ExePath = Join-Path $scriptRoot "dist\NoDoubtScanner\NoDoubtScanner.exe"
}

$resolved = Resolve-Path -LiteralPath $ExePath -ErrorAction SilentlyContinue
if (-not $resolved) {
    throw "Executable not found: $ExePath. Build it with build.ps1, or pass -ExePath."
}
$exe = $resolved.Path
if (-not $exe.EndsWith(".exe", [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Shortcut target must be the NoDoubtScanner.exe file: $exe"
}
if (-not $env:LOCALAPPDATA) {
    throw "LOCALAPPDATA is not set, so the per-user install folder cannot be found."
}

$dataDir = [System.IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "NoDoubtScanner"))
$destParent = Join-Path $env:LOCALAPPDATA "Programs"
$destFull = [System.IO.Path]::GetFullPath((Join-Path $destParent "NoDoubtScanner"))
if ($destFull -eq $dataDir -or $destFull.StartsWith($dataDir + [System.IO.Path]::DirectorySeparatorChar)) {
    throw "Refusing to install into the user data folder $dataDir."
}
$sourceDir = [System.IO.Path]::GetFullPath((Split-Path -Parent $exe))
if ($sourceDir -ne $destFull) {
    New-Item -ItemType Directory -Force -Path $destParent | Out-Null
    if (Test-Path -LiteralPath $destFull) {
        Remove-Item -LiteralPath $destFull -Recurse -Force
    }
    Copy-Item -LiteralPath $sourceDir -Destination $destFull -Recurse
}
$installedExe = Join-Path $destFull "NoDoubtScanner.exe"
if (-not (Test-Path -LiteralPath $installedExe)) {
    throw "Install did not produce $installedExe."
}

New-Item -ItemType Directory -Force -Path $programs | Out-Null
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($linkPath)
$shortcut.TargetPath = $installedExe
$shortcut.WorkingDirectory = $destFull
$shortcut.Description = "NoDoubt Scanner"
$shortcut.Save()
Write-Host "Installed $destFull"
Write-Host "Created $linkPath"
Write-Host "Target $installedExe"
