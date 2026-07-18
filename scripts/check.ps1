[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$Python = if (Test-Path -LiteralPath $VenvPython) { $VenvPython } else { "python" }

Set-Location -LiteralPath $ProjectRoot

Write-Host "Checking project assets"
& $Python scripts\verify_project.py

Write-Host "Compiling Python sources"
& $Python -m compileall -q backend frontend scripts

Write-Host "Running Ruff"
& $Python -m ruff check backend frontend tests

Write-Host "Running pytest"
& $Python -m pytest

Write-Host "All MerchantShield checks passed."
