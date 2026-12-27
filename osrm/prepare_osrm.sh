#!/usr/bin/env bash
# Chuẩn bị dữ liệu OSRM (chạy MỘT LẦN, từ thư mục gốc repo): bash osrm/prepare_osrm.sh
# Cần Docker, cấp >= 6 GB RAM cho Docker.
set -euo pipefail
IMAGE="ghcr.io/project-osrm/osrm-backend"
DATA_DIR="$(cd "$(dirname "$0")" && pwd)/data"
PBF="$DATA_DIR/vietnam-latest.osm.pbf"
mkdir -p "$DATA_DIR"

if [ ! -f "$PBF" ]; then
  echo "[1/4] Tải bản đồ Việt Nam từ Geofabrik..."
  curl -L -o "$PBF" https://download.geofabrik.de/asia/vietnam-latest.osm.pbf
else
  echo "[1/4] Đã có $PBF, bỏ qua bước tải."
fi
echo "[2/4] osrm-extract..."
docker run --rm -t -v "$DATA_DIR:/data" "$IMAGE" osrm-extract -p /opt/car.lua /data/vietnam-latest.osm.pbf
echo "[3/4] osrm-partition..."
docker run --rm -t -v "$DATA_DIR:/data" "$IMAGE" osrm-partition /data/vietnam-latest.osrm
echo "[4/4] osrm-customize..."
docker run --rm -t -v "$DATA_DIR:/data" "$IMAGE" osrm-customize /data/vietnam-latest.osrm
echo
echo "Xong. Khởi động: docker compose -f osrm/docker-compose.yml up -d"
echo "Rồi đặt OSRM_BASE_URL=http://127.0.0.1:5000 trong backend/.env"
