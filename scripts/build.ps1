# Construiește local .exe-ul și (dacă e instalat Inno Setup) installer-ul.
# Rulează din folderul proiectului:  powershell -ExecutionPolicy Bypass -File scripts\build.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\pyinstaller solar_evidenta.spec --noconfirm

$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (Test-Path $iscc) {
    & $iscc installer\SolarEvidenta.iss
    Write-Host "Installer: installer\Output\" -ForegroundColor Green
} else {
    Write-Host "Inno Setup nu e instalat — ai doar dist\SolarEvidenta\SolarEvidenta.exe" -ForegroundColor Yellow
}
