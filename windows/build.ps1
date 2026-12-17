# Homestream Server — Windows build pipeline.
#
# Usage:  powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1
#
# Steps:  0. tests            1. SPA build (web\ -> web\dist)
#         2. PyInstaller exe  3. dist assembly (icon, web, WinSW, ffmpeg)
#         4. NSIS installer   -> build\homestream-server-<VERSION>-x64-setup.exe
#         (VERSION is read from installer.nsi — the single source of truth)
#
# Prerequisites (once per machine):
#   - server\.venv with project deps + pyinstaller
#   - node/npm (SPA), NSIS 3.x (makensis.exe)
#   - WinSW 2.x cached at $env:TEMP\winbuild\WinSW-x64.exe (else downloaded)
#   - ffmpeg: a local Gyan *essentials* build is used if found, else the
#     essentials zip is downloaded once and cached in $env:TEMP.

$ErrorActionPreference = "Stop"

# Desktop shells (Hermes & co) may export PYTHONPATH pointing at another
# venv; a leaked foreign-ABI package would end up inside the frozen exe.
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue

$Root   = Split-Path $PSScriptRoot -Parent
$Build  = Join-Path $Root "build"
$Dist   = Join-Path $Build "dist\HomestreamServer"
$VenvPy = Join-Path $Root "server\.venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    throw "server\.venv not found — create it and install server requirements + pyinstaller"
}

# 0. Tests ------------------------------------------------------------------
Write-Host "== tests =="
Push-Location (Join-Path $Root "server")
& $VenvPy -m pytest tests/ -q
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "tests failed" }
Pop-Location

# 1. SPA --------------------------------------------------------------------
Write-Host "== SPA build =="
Push-Location (Join-Path $Root "web")
npm run build
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm build failed" }
Pop-Location

# 2. PyInstaller --------------------------------------------------------------
Write-Host "== PyInstaller =="
Push-Location $PSScriptRoot
& $VenvPy -m PyInstaller homestream-server.spec --noconfirm `
    --distpath (Join-Path $Build "dist") --workpath (Join-Path $Build "work")
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "PyInstaller failed" }
Pop-Location

# 3. Dist assembly -------------------------------------------------------------
Write-Host "== dist assembly =="

# icon.ico at the dist root (installer shortcuts + registry DisplayIcon;
# PyInstaller puts the datas copy under _internal\, the installer needs the root one)
Copy-Item (Join-Path $Root "desktop\src-tauri\icons\icon.ico") $Dist -Force

# SPA next to the exe — the frozen server serves <exe dir>\web\dist
if (Test-Path (Join-Path $Dist "web")) { Remove-Item (Join-Path $Dist "web") -Recurse -Force }
New-Item -ItemType Directory -Force (Join-Path $Dist "web") | Out-Null
Copy-Item (Join-Path $Root "web\dist") (Join-Path $Dist "web\dist") -Recurse -Force

# WinSW service wrapper (v2: winsw.exe auto-loads winsw.xml beside itself)
$winsw = Join-Path $Dist "winsw.exe"
if (-not (Test-Path $winsw)) {
    $cached = Join-Path $env:TEMP "winbuild\WinSW-x64.exe"
    if (Test-Path $cached) {
        Copy-Item $cached $winsw
    } else {
        New-Item -ItemType Directory -Force (Split-Path $cached) | Out-Null
        Invoke-WebRequest "https://github.com/winsw/winsw/releases/download/v2.12.0/WinSW-x64.exe" -OutFile $winsw
    }
}

# ffmpeg for HLS transcoding (only ffmpeg.exe is needed; hls.py never calls ffprobe)
$ffmpeg = Join-Path $Dist "ffmpeg\ffmpeg.exe"
if (-not (Test-Path $ffmpeg)) {
    New-Item -ItemType Directory -Force (Join-Path $Dist "ffmpeg") | Out-Null
    $local = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Gyan.FFmpeg*\*essentials*\bin\ffmpeg.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($local) {
        Copy-Item $local.FullName $ffmpeg
    } else {
        $zip = Join-Path $env:TEMP "ffmpeg-essentials.zip"
        if (-not (Test-Path $zip)) {
            Invoke-WebRequest "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $zip
        }
        $extract = Join-Path $env:TEMP "ffmpeg-essentials"
        if (Test-Path $extract) { Remove-Item $extract -Recurse -Force }
        Expand-Archive $zip $extract
        $exe = Get-ChildItem (Join-Path $extract "*\bin\ffmpeg.exe") | Select-Object -First 1
        if (-not $exe) { throw "ffmpeg.exe not found in the essentials archive" }
        Copy-Item $exe.FullName $ffmpeg
    }
}

# 4. NSIS installer -------------------------------------------------------------
Write-Host "== NSIS =="
# Version comes from installer.nsi (!define VERSION "...") so the setup filename,
# the registry DisplayVersion and this script never drift apart.
$nsi = Get-Content (Join-Path $PSScriptRoot "installer.nsi") -Raw
if ($nsi -match '!define\s+VERSION\s+"([^"]+)"') { $Version = $Matches[1] }
else { throw "VERSION not defined in installer.nsi" }
$makensis = @(
    "${env:ProgramFiles(x86)}\NSIS\makensis.exe",
    "${env:ProgramFiles}\NSIS\makensis.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $makensis) { throw "makensis.exe not found — install NSIS 3.x" }
Push-Location $PSScriptRoot
& $makensis installer.nsi
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "makensis failed" }
Pop-Location

$setup = Join-Path $Build "homestream-server-$Version-x64-setup.exe"
Write-Host ""
Write-Host "OK -> $setup"
Write-Host ("     size: {0:N1} MB" -f ((Get-Item $setup).Length / 1MB))