# Chuẩn bị dữ liệu OSRM (chạy MỘT LẦN, từ thư mục gốc repo, PowerShell):
#     powershell -ExecutionPolicy Bypass -File osrm\prepare_osrm.ps1
# Cần Docker Desktop đang chạy, cấp cho Docker >= 6 GB RAM (Settings > Resources).
$ErrorActionPreference = "Stop"
$Image = "ghcr.io/project-osrm/osrm-backend"
$DataDir = Join-Path $PSScriptRoot "data"
$Pbf = Join-Path $DataDir "vietnam-latest.osm.pbf"
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null

if (-not (Test-Path $Pbf)) {
    Write-Host "[1/4] Tải bản đồ Việt Nam từ Geofabrik (vài trăm MB)..."
    Invoke-WebRequest -Uri "https://download.geofabrik.de/asia/vietnam-latest.osm.pbf" -OutFile $Pbf
} else {
    Write-Host "[1/4] Đã có $Pbf, bỏ qua bước tải."
}

Write-Host "[2/4] osrm-extract (profile ô tô, lâu nhất: 5-20 phút)..."
docker run --rm -t -v "${DataDir}:/data" $Image osrm-extract -p /opt/car.lua /data/vietnam-latest.osm.pbf
if ($LASTEXITCODE -ne 0) { throw "osrm-extract lỗi (thường do Docker thiếu RAM)" }

Write-Host "[3/4] osrm-partition..."
docker run --rm -t -v "${DataDir}:/data" $Image osrm-partition /data/vietnam-latest.osrm
if ($LASTEXITCODE -ne 0) { throw "osrm-partition lỗi" }

Write-Host "[4/4] osrm-customize..."
docker run --rm -t -v "${DataDir}:/data" $Image osrm-customize /data/vietnam-latest.osrm
if ($LASTEXITCODE -ne 0) { throw "osrm-customize lỗi" }

Write-Host ""
Write-Host "Xong. Khởi động máy chủ: docker compose -f osrm/docker-compose.yml up -d"
Write-Host "Rồi đặt OSRM_BASE_URL=http://127.0.0.1:5000 trong backend/.env"
