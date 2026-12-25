param([switch]$Motorbike)
$ErrorActionPreference = "Stop"
$Image = "ghcr.io/project-osrm/osrm-backend"
$DataDir = Join-Path $PSScriptRoot "data"
$Pbf = Join-Path $DataDir "vietnam-latest.osm.pbf"
$Name = "vietnam-latest"; $LuaFile = "/opt/car.lua"; $Up = "up -d"; $EnvLine = "OSRM_BASE_URL=http://127.0.0.1:5000"
if ($Motorbike) {
    $Name = "vietnam-motorbike"; $LuaFile = "/opt/motorbike.lua"
    $Up = "--profile motorbike up -d"; $EnvLine = "OSRM_MOTORBIKE_URL=http://127.0.0.1:5001"
}
$Lua = Join-Path $PSScriptRoot "motorbike.lua"
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null

if (-not (Test-Path $Pbf)) {
    Write-Host "[1/4] Tải bản đồ Việt Nam từ Geofabrik (vài trăm MB)..."
    Invoke-WebRequest -Uri "https://download.geofabrik.de/asia/vietnam-latest.osm.pbf" -OutFile $Pbf
} else {
    Write-Host "[1/4] Đã có $Pbf, bỏ qua bước tải."
}

$InputPbf = Join-Path $DataDir "$Name.osm.pbf"
if ($Motorbike) { Copy-Item $Pbf $InputPbf }
Write-Host "[2/4] osrm-extract ($LuaFile, lâu nhất: 5-20 phút)..."
docker run --rm -t -v "${DataDir}:/data" -v "${Lua}:/opt/motorbike.lua:ro" $Image osrm-extract -p $LuaFile "/data/$Name.osm.pbf"
if ($LASTEXITCODE -ne 0) { throw "osrm-extract lỗi (thường do Docker thiếu RAM)" }

if ($Motorbike) { Remove-Item $InputPbf }

Write-Host "[3/4] osrm-partition..."
docker run --rm -t -v "${DataDir}:/data" $Image osrm-partition "/data/$Name.osrm"
if ($LASTEXITCODE -ne 0) { throw "osrm-partition lỗi" }

Write-Host "[4/4] osrm-customize..."
docker run --rm -t -v "${DataDir}:/data" $Image osrm-customize "/data/$Name.osrm"
if ($LASTEXITCODE -ne 0) { throw "osrm-customize lỗi" }

Write-Host ""
Write-Host "Xong. Khởi động máy chủ: docker compose -f osrm/docker-compose.yml $Up"
Write-Host "Rồi đặt $EnvLine trong backend/.env"
