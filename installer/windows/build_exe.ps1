# Build a windowed executable with PyInstaller (run from repo root recommended).
# Prerequisites: Python 3.11+, pip, ODBC driver on target machines for SQL Server.
$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $Root

python -m pip install --upgrade pip pyinstaller
python -m pip install -e .

$pyiArgs = @(
    "--noconfirm",
    "--clean",
    "--name", "SEAOIngestion",
    "--windowed",
    "--paths", ".",
    "--collect-all", "PySide6",
    "app/main.py"
)
python -m PyInstaller @pyiArgs

$distExe = Join-Path $Root "dist\SEAOIngestion\SEAOIngestion.exe"
Write-Host ""
Write-Host "=== Run this executable (final output) ===" -ForegroundColor Green
Write-Host $distExe
Write-Host ""
Write-Host "Do NOT run SEAOIngestion.exe under .\build\ — that folder is incomplete and will fail to load python312.dll." -ForegroundColor Yellow
Write-Host ""

if (Test-Path $distExe) {
    Start-Process explorer.exe -ArgumentList (Join-Path $Root "dist\SEAOIngestion")
}
