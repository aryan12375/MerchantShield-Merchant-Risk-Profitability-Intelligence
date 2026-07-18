[CmdletBinding()]
param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $ProjectRoot

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPython)) {
    Write-Host "Creating .venv with $Python"
    & $Python -m venv .venv
}

Write-Host "Upgrading pip"
& $VenvPython -m pip install --upgrade pip

Write-Host "Installing backend and developer dependencies"
& $VenvPython -m pip install --requirement requirements.txt

Write-Host "Installing Streamlit frontend dependencies"
& $VenvPython -m pip install --requirement frontend\requirements.txt

Write-Host "Verifying project assets"
& $VenvPython scripts\verify_project.py

Write-Host "MerchantShield environment is ready."
Write-Host "Next (recommended SQLite demo): ./scripts/dev.ps1"
Write-Host "PostgreSQL only: Copy-Item .env.example .env before running dev.ps1."
