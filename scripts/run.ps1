# 启动开发服务器（优先使用 uv，未安装时回退到 .venv）
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (Get-Command uv -ErrorAction SilentlyContinue) {
    & uv run python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
    exit $LASTEXITCODE
}

$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    throw "未找到 uv 和 .venv，请先执行 powershell -ExecutionPolicy Bypass -File scripts/bootstrap.ps1"
}

& $py -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
