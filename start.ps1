# Chạy toàn bộ hệ thống bằng một lệnh (Windows PowerShell), từ thư mục gốc repo:
#     powershell -ExecutionPolicy Bypass -File start.ps1            # OSRM riêng (nếu đã chuẩn bị) + backend + frontend
#     powershell -ExecutionPolicy Bypass -File start.ps1 -NoOsrm    # bỏ qua OSRM riêng, dùng OSRM_BASE_URL trong backend\.env
#     powershell -ExecutionPolicy Bypass -File start.ps1 -NoVenv    # dùng Python đang có thay vì môi trường .venv
# Lần đầu tự tạo .venv, cài thư viện backend và frontend (vài phút).
# Backend và frontend chạy trong hai cửa sổ PowerShell riêng; đóng cửa sổ (hoặc Ctrl+C trong đó) để tắt.
# OSRM chạy nền trong Docker: tắt bằng  docker compose -f osrm/docker-compose.yml down
param(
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

# ---------- 1. Python + thư viện backend ----------
$VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if ($NoVenv) {
    $Python = (Get-Command python -ErrorAction Stop).Source
} else {
    if (-not (Test-Path $VenvPython)) {
        Write-Host "[1/4] Tạo môi trường Python .venv ..."
        if (Test-Command py) { & py -3.12 -m venv .venv }
        if (-not (Test-Path $VenvPython)) {
            if (-not (Test-Command python)) { throw "Chưa cài Python 3.12 (https://www.python.org/downloads/)" }
            & python -m venv .venv
        }
        if (-not (Test-Path $VenvPython)) { throw "Không tạo được .venv. Kiểm tra lại cài đặt Python 3.12." }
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

# ---------- 2. Thư viện frontend ----------
if (-not (Test-Command npm)) { throw "Chưa cài Node.js 20+ (https://nodejs.org)." }
$Modules = "frontend\node_modules"
if (-not (Test-Path $Modules) -or (Get-Item frontend\package-lock.json).LastWriteTime -gt (Get-Item $Modules).LastWriteTime) {
    Write-Host "[2/4] Cài thư viện frontend (npm ci) ..."
    Push-Location frontend
    try { & npm ci --no-audit --no-fund; if ($LASTEXITCODE -ne 0) { throw "npm ci lỗi, xem thông báo ở trên." } }
    finally { Pop-Location }
} else {
    Write-Host "[2/4] Thư viện frontend đã cài, bỏ qua."
}

# ---------- 3. OSRM riêng (nếu đã chạy osrm\prepare.ps1) ----------
$OsrmEnv = ""
if (-not $NoOsrm -and (Test-Path "osrm\data\vietnam-latest.osrm*")) {
    $dockerOk = $false
    if (Test-Command docker) {
        try { & docker info *> $null; $dockerOk = ($LASTEXITCODE -eq 0) } catch { $dockerOk = $false }
    }
    if ($dockerOk) {
        Write-Host "[3/4] Bật OSRM riêng (docker compose) ..."
        & docker compose -f osrm/docker-compose.yml up -d
        # Chỉ cho lần chạy này, không sửa backend\.env
        $OsrmEnv = "`$env:OSRM_BASE_URL = 'http://127.0.0.1:5000'; "
    } else {
        Write-Host "[3/4] Có dữ liệu OSRM nhưng Docker Desktop chưa chạy: dùng OSRM_BASE_URL trong backend\.env (hoặc máy chủ demo)."
    }
} else {
    Write-Host "[3/4] Không dùng OSRM riêng: dùng OSRM_BASE_URL trong backend\.env (hoặc máy chủ demo công cộng)."
}

# ---------- 4. Backend + frontend ----------
foreach ($port in @($BackendPort, $FrontendPort)) {
    if (Test-PortBusy $port) { throw "Cổng $port đang bị chiếm (có thể backend/frontend cũ còn chạy). Tắt nó rồi chạy lại." }
}

Write-Host "[4/4] Mở cửa sổ backend (http://127.0.0.1:$BackendPort/docs) và frontend (http://localhost:$FrontendPort) ..."
$BackendDir = Join-Path $PSScriptRoot "backend"
$FrontendDir = Join-Path $PSScriptRoot "frontend"
$backendCmd = "$OsrmEnv`$Host.UI.RawUI.WindowTitle = 'Logistics ETA - backend'; Set-Location '$BackendDir'; & '$Python' -m uvicorn app.main:app --reload --port $BackendPort"
$frontendCmd = "`$Host.UI.RawUI.WindowTitle = 'Logistics ETA - frontend'; Set-Location '$FrontendDir'; npm run dev -- --port $FrontendPort --strictPort"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $backendCmd | Out-Null
Start-Process powershell -ArgumentList "-NoExit", "-Command", $frontendCmd | Out-Null

# Chờ backend sẵn sàng rồi mở trình duyệt
for ($i = 0; $i -lt 60; $i++) {
    try {
        Invoke-WebRequest -Uri "http://127.0.0.1:$BackendPort/health" -UseBasicParsing -TimeoutSec 1 | Out-Null
        Write-Host "Backend đã sẵn sàng. Mở http://localhost:$FrontendPort"
        Start-Process "http://localhost:$FrontendPort"
        exit 0
    } catch { Start-Sleep -Seconds 1 }
}
Write-Host "Backend chưa phản hồi sau 60 giây: xem lỗi trong cửa sổ 'Logistics ETA - backend'."
