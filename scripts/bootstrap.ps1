# Create/sync the uv-managed virtual environment.
param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "[bootstrap] uv not found."
    Write-Host "[bootstrap] install it first:"
    Write-Host '  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"'
    exit 1
}

if ($Force -and (Test-Path ".venv")) {
    Write-Host "[bootstrap] removing old venv ..."
    Remove-Item -Recurse -Force ".venv"
}

Write-Host "[bootstrap] uv sync ..."
& uv sync
if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }

Write-Host ("[bootstrap] done. Python: " + (& uv run python --version))
