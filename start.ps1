param(
    [switch]$Dev,
    [switch]$NoOsrm,
    [switch]$NoVenv
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$BackendPort = 8000
$FrontendPort = 5173

function Test-Command($name) { return [bool](Get-Command $name -ErrorAction SilentlyContinue) }
function Test-PortBusy($port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try { $client.Connect("127.0.0.1", $port); return $true } catch { return $false } finally { $client.Close() }
}

$VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if ($NoVenv) {
    $Python = (Get-Command python -ErrorAction Stop).Source
} else {
    if (-not (Test-Path $VenvPython)) {
        Write-Host "[1/4] Tạo môi trường Python .venv ..."
        if (Test-Command py) { & py -3.14 -m venv .venv }
        if (-not (Test-Path $VenvPython)) {
            if (-not (Test-Command python)) { throw "Chưa cài Python 3.14 (https://www.python.org/downloads/)" }
            & python -m venv .venv
        }
        if (-not (Test-Path $VenvPython)) { throw "Không tạo được .venv. Kiểm tra lại cài đặt Python 3.14." }
    }
    $Python = $VenvPython
}

$ReqHash = (Get-FileHash backend\requirements.txt -Algorithm MD5).Hash
$Stamp = Join-Path $PSScriptRoot ".venv\.requirements-$ReqHash"
if ($NoVenv -or -not (Test-Path $Stamp)) {
    Write-Host "[1/4] Cài thư viện backend (backend\requirements.txt) ..."
    & $Python -m pip install -q -r backend\requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "pip install lỗi, xem thông báo ở trên." }
    if (-not $NoVenv) {
        Remove-Item (Join-Path $PSScriptRoot ".venv\.requirements-*") -ErrorAction SilentlyContinue
        New-Item -ItemType File -Path $Stamp | Out-Null
    }
} else {
    Write-Host "[1/4] Thư viện backend đã cài, bỏ qua."
}

if (-not (Test-Command npm)) { throw "Chưa cài Node.js 20+ (https://nodejs.org)." }
$Modules = "frontend\node_modules"
if (-not (Test-Path $Modules) -or (Get-Item frontend\package-lock.json).LastWriteTime -gt (Get-Item $Modules).LastWriteTime) {
    Write-Host "[2/4] Cài thư viện frontend (npm ci) ..."
    Push-Location frontend
    try { & npm.cmd ci --no-audit --no-fund; if ($LASTEXITCODE -ne 0) { throw "npm ci lỗi, xem thông báo ở trên." } }
    finally { Pop-Location }
} else {
    Write-Host "[2/4] Thư viện frontend đã cài, bỏ qua."
}

if (-not $NoOsrm -and (Test-Path "osrm\data\vietnam-latest.osrm*")) {
    $dockerOk = $false
    if (Test-Command docker) {
        try { & docker info *> $null; $dockerOk = ($LASTEXITCODE -eq 0) } catch { $dockerOk = $false }
    }
    if ($dockerOk) {
        Write-Host "[3/4] Bật OSRM riêng (docker compose) ..."
        & docker compose -f osrm/docker-compose.yml up -d
        $env:OSRM_BASE_URL = "http://127.0.0.1:5000"
    } else {
        Write-Host "[3/4] Có dữ liệu OSRM nhưng Docker Desktop chưa chạy: dùng OSRM_BASE_URL trong backend\.env (hoặc máy chủ demo)."
    }
} else {
    Write-Host "[3/4] Không dùng OSRM riêng: dùng OSRM_BASE_URL trong backend\.env (hoặc máy chủ demo công cộng)."
}

function Get-EnvFileValue($name) {
    if (-not (Test-Path "backend\.env")) { return "" }
    $line = Get-Content "backend\.env" -Encoding UTF8 | Where-Object { $_ -match "^\s*$name\s*=" } | Select-Object -First 1
    if (-not $line) { return "" }
    return ($line -split "=", 2)[1].Trim().Trim('"').Trim("'")
}

foreach ($name in @("EXT_SECRET", "EXT_BOOTSTRAP_DEMO", "EXT_BACKUP_DIR")) {
    if (-not [Environment]::GetEnvironmentVariable($name)) { [Environment]::SetEnvironmentVariable($name, (Get-EnvFileValue $name)) }
}
if (-not $env:EXT_SECRET) { $env:EXT_SECRET = -join ((1..64) | ForEach-Object { "{0:x}" -f (Get-Random -Maximum 16) }) }
if (-not $env:EXT_BOOTSTRAP_DEMO) { $env:EXT_BOOTSTRAP_DEMO = "1" }
if ($env:EXT_BOOTSTRAP_DEMO -eq "1") {
    Write-Host "      Tài khoản mẫu: admin, manager, shipper, customer (mật khẩu 12345678; tài khoản đã có giữ mật khẩu cũ)"
}

if (-not $env:EXT_BACKUP_DIR) { $env:EXT_BACKUP_DIR = Join-Path $HOME "LogisticsETA-sao-luu" }

if (-not $Dev) {
    if (Test-PortBusy $BackendPort) { throw "Cổng $BackendPort đang bị chiếm (có thể backend cũ còn chạy). Tắt nó rồi chạy lại." }

    Write-Host "[4/4] Build frontend (frontend\dist) ..."
    Push-Location frontend
    try { & npm.cmd run build; if ($LASTEXITCODE -ne 0) { throw "npm run build lỗi, xem thông báo ở trên." } }
    finally { Pop-Location }

    Write-Host "Chạy backend + giao diện trên 1 địa chỉ duy nhất: http://127.0.0.1:$BackendPort  (mở rộng: http://127.0.0.1:$BackendPort/ext, Ctrl+C để tắt)"
    Set-Location (Join-Path $PSScriptRoot "backend")
    & $Python -m uvicorn logistics.main:app --port $BackendPort
    exit $LASTEXITCODE
}

foreach ($port in @($BackendPort, $FrontendPort)) {
    if (Test-PortBusy $port) { throw "Cổng $port đang bị chiếm (có thể backend/frontend cũ còn chạy). Tắt nó rồi chạy lại." }
}

Write-Host "[4/4] (-Dev) Mở cửa sổ backend (http://127.0.0.1:$BackendPort/docs, giao diện mở rộng http://127.0.0.1:$BackendPort/ext) và frontend (http://localhost:$FrontendPort) ..."
$BackendDir = Join-Path $PSScriptRoot "backend"
$FrontendDir = Join-Path $PSScriptRoot "frontend"
$backendCmd = "`$Host.UI.RawUI.WindowTitle = 'Logistics ETA - backend'; Set-Location '$BackendDir'; & '$Python' -m uvicorn logistics.main:app --reload --port $BackendPort"
$frontendCmd = "`$Host.UI.RawUI.WindowTitle = 'Logistics ETA - frontend'; Set-Location '$FrontendDir'; npm run dev -- --port $FrontendPort --strictPort"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $backendCmd | Out-Null
Start-Process powershell -ArgumentList "-NoExit", "-Command", $frontendCmd | Out-Null

for ($i = 0; $i -lt 60; $i++) {
    try {
        Invoke-WebRequest -Uri "http://127.0.0.1:$BackendPort/health" -UseBasicParsing -TimeoutSec 1 | Out-Null
        Write-Host "Backend đã sẵn sàng. Mở http://localhost:$FrontendPort"
        Start-Process "http://localhost:$FrontendPort"
        exit 0
    } catch { Start-Sleep -Seconds 1 }
}
Write-Host "Backend chưa phản hồi sau 60 giây: xem lỗi trong cửa sổ 'Logistics ETA - backend'."

