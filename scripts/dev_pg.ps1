# 一键启动本地 PostgreSQL 16 + pgvector（pgserver 内置二进制，免安装）
#
# 适用于没有安装 PostgreSQL / Docker 的开发机。二进制与数据目录放在
# %LOCALAPPDATA%\industrial-rag，不会污染项目目录。
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File scripts/dev_pg.ps1 start
#   powershell -ExecutionPolicy Bypass -File scripts/dev_pg.ps1 status
#   powershell -ExecutionPolicy Bypass -File scripts/dev_pg.ps1 stop
#   powershell -ExecutionPolicy Bypass -File scripts/dev_pg.ps1 remove
#
# 默认端口 5432，与 .env 的 PG_PORT 一致；如端口被占用可加 -Port 5433。

param(
    [ValidateSet("start", "stop", "status", "remove")]
    [string]$Action = "start",
    [int]$Port = 5432
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Base = Join-Path $env:LOCALAPPDATA "industrial-rag"
$PgHome = Join-Path $Base "pgserver"
$PgData = Join-Path $Base "pgdata"
$Bin = Join-Path $PgHome "pgserver\pginstall\bin"
$Py = Join-Path $Root ".venv\Scripts\python.exe"

function Ensure-PgBinaries {
    if (Test-Path (Join-Path $Bin "pg_ctl.exe")) { return }
    New-Item -ItemType Directory -Force -Path $PgHome | Out-Null
    Write-Host "[安装] 下载 pgserver（内置 PostgreSQL 16 + pgvector，约 13MB）..."
    # 只使用其中的 PostgreSQL 二进制，不 import 该包，因此指定 cp312/win_amd64
    # 轮子即可（pgserver 目前未提供 Python 3.13 的轮子）。
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        & uv pip install "pgserver==0.1.4" --target $PgHome `
            --only-binary :all: --no-deps `
            --python-version 3.12 --python-platform x86_64-pc-windows-msvc
    }
    else {
        if (-not (Test-Path $Py)) {
            throw "未找到 uv 和 .venv，请先运行 scripts/bootstrap.ps1 安装依赖。"
        }
        & $Py -m pip install "pgserver==0.1.4" --target $PgHome `
            --only-binary=:all: --no-deps --disable-pip-version-check `
            --platform win_amd64 --python-version 3.12 --implementation cp
    }
    if ($LASTEXITCODE -ne 0) { throw "pgserver 安装失败，请检查网络或安装源配置。" }
    if (-not (Test-Path (Join-Path $Bin "pg_ctl.exe"))) {
        throw "pgserver 安装后未找到 pg_ctl.exe，目录可能不完整。"
    }
    Write-Host "[完成] pgserver 已安装到 $PgHome"
}

function Test-Running {
    if (-not (Test-Path (Join-Path $Bin "pg_ctl.exe"))) { return $false }
    if (-not (Test-Path (Join-Path $PgData "PG_VERSION"))) { return $false }
    & "$Bin\pg_ctl.exe" -D $PgData status *> $null
    return $LASTEXITCODE -eq 0
}

function Show-Connection {
    $versionFile = Join-Path $PgData "PG_VERSION"
    $version = if (Test-Path $versionFile) { (Get-Content $versionFile -TotalCount 1) } else { "?" }
    Write-Host ""
    Write-Host "[完成] PostgreSQL $version + pgvector 已就绪"
    Write-Host ("  地址: 127.0.0.1:{0}  用户: postgres  认证: trust（无需密码）" -f $Port)
    Write-Host ("  数据: {0}" -f $PgData)
    Write-Host "  说明: 向量表由 PGVectorStore 自动创建，无需手工建表"
    Write-Host ""
    Write-Host "下一步："
    Write-Host "  uv run python scripts\init_db.py"
    Write-Host "  uv run python scripts\ingest.py"
    Write-Host "  uv run python -m uvicorn app.main:app --reload --port 8000"
}

switch ($Action) {
    "start" {
        Ensure-PgBinaries

        if (-not (Test-Path (Join-Path $PgData "PG_VERSION"))) {
            Write-Host "[初始化] 创建数据目录 $PgData"
            New-Item -ItemType Directory -Force -Path $PgData | Out-Null
            & "$Bin\initdb.exe" -D $PgData -U postgres --auth=trust -E UTF8 --locale=C | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "initdb 失败，请查看上方输出。" }
        }

        if (Test-Running) {
            Write-Host "[跳过] PostgreSQL 已在运行（数据目录 $PgData）"
        }
        else {
            Write-Host "[启动] PostgreSQL 监听 127.0.0.1:$Port ..."
            & "$Bin\pg_ctl.exe" -D $PgData -l "$PgData\server.log" `
                -o "-p $Port -h 127.0.0.1" start
            if ($LASTEXITCODE -ne 0) {
                throw "启动失败，请查看日志：$PgData\server.log（常见原因：端口被占用）"
            }
        }

        $ready = $false
        for ($i = 0; $i -lt 30; $i++) {
            & "$Bin\pg_isready.exe" -h 127.0.0.1 -p $Port *> $null
            if ($LASTEXITCODE -eq 0) { $ready = $true; break }
            Start-Sleep -Milliseconds 500
        }
        if (-not $ready) {
            throw "PostgreSQL 未在预期时间内就绪，请查看日志：$PgData\server.log"
        }
        Show-Connection
    }

    "stop" {
        if (-not (Test-Running)) {
            Write-Host "[跳过] PostgreSQL 未运行"
            return
        }
        & "$Bin\pg_ctl.exe" -D $PgData stop -m fast
        if ($LASTEXITCODE -ne 0) { throw "停止失败，请查看 $PgData\server.log" }
        Write-Host "[完成] PostgreSQL 已停止（数据保留在 $PgData）"
    }

    "status" {
        if (Test-Running) {
            Write-Host "[运行中] 数据目录 $PgData"
            & "$Bin\pg_ctl.exe" -D $PgData status
        }
        else {
            Write-Host "[未运行] 请执行 scripts/dev_pg.ps1 start"
        }
    }

    "remove" {
        if (Test-Running) {
            & "$Bin\pg_ctl.exe" -D $PgData stop -m fast | Out-Null
        }
        if (Test-Path $Base) {
            Remove-Item -Recurse -Force $Base
            Write-Host "[完成] 已删除 $Base（二进制与数据）"
        }
        else {
            Write-Host "[跳过] $Base 不存在"
        }
    }
}
