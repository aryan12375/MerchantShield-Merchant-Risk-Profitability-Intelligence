[CmdletBinding()]
param(
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $VenvPython)) {
    throw "Missing .venv. Run ./scripts/bootstrap.ps1 first."
}

Set-Location -LiteralPath $ProjectRoot

# Load a local .env as process environment without evaluating its contents.
# Values are split only at the first '='; no PowerShell expression, command,
# interpolation, or dot-sourcing is performed.
$EnvFile = Join-Path $ProjectRoot ".env"
if (Test-Path -LiteralPath $EnvFile) {
    foreach ($Line in Get-Content -LiteralPath $EnvFile) {
        $Trimmed = $Line.Trim()
        if (-not $Trimmed -or $Trimmed.StartsWith("#")) {
            continue
        }
        $Separator = $Trimmed.IndexOf("=")
        if ($Separator -lt 1) {
            throw "Invalid .env entry (expected NAME=value): $Trimmed"
        }
        $Name = $Trimmed.Substring(0, $Separator).Trim()
        if ($Name -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') {
            throw "Invalid .env variable name: $Name"
        }
        $Value = $Trimmed.Substring($Separator + 1).Trim()
        if ($Value.Length -ge 2) {
            $First = $Value.Substring(0, 1)
            $Last = $Value.Substring($Value.Length - 1, 1)
            if (($First -eq '"' -and $Last -eq '"') -or ($First -eq "'" -and $Last -eq "'")) {
                $Value = $Value.Substring(1, $Value.Length - 2)
            }
        }
        [Environment]::SetEnvironmentVariable($Name, $Value, "Process")
    }
    Write-Host "Loaded local settings from .env"
}

$ApiArguments = @(
    "-m", "uvicorn", "backend.main:app",
    "--host", "0.0.0.0",
    "--port", "8000"
)
$ApiProcess = Start-Process `
    -FilePath $VenvPython `
    -ArgumentList $ApiArguments `
    -WorkingDirectory $ProjectRoot `
    -PassThru `
    -NoNewWindow

try {
    Write-Host "Starting API on http://localhost:8000"
    $ApiReady = $false
    foreach ($Attempt in 1..120) {
        if ($ApiProcess.HasExited) {
            throw "The API process exited during startup with code $($ApiProcess.ExitCode)."
        }
        try {
            # Windows PowerShell can spend more than the one-second timeout
            # attempting IPv6 for `localhost` before falling back to IPv4.
            # The development API listens on IPv4, so probe it explicitly.
            $Response = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -UseBasicParsing -TimeoutSec 1
            if ($Response.StatusCode -eq 200) {
                $ApiReady = $true
                break
            }
        }
        catch {
            Start-Sleep -Milliseconds 500
        }
    }

    if (-not $ApiReady) {
        throw "The API did not become healthy on port 8000 within 60 seconds."
    }

    Write-Host "API is healthy."
    Write-Host "Starting Streamlit on http://localhost:8501"
    $Arguments = @(
        "-m", "streamlit", "run", "frontend/app.py",
        "--server.address=0.0.0.0",
        "--server.port=8501"
    )
    if ($NoBrowser) {
        $Arguments += "--server.headless=true"
    }

    & $VenvPython @Arguments
}
finally {
    if ($ApiProcess -and -not $ApiProcess.HasExited) {
        Stop-Process -Id $ApiProcess.Id -Force -ErrorAction SilentlyContinue
    }
}
