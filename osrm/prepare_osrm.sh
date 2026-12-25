#!/usr/bin/env bash
set -euo pipefail
IMAGE="ghcr.io/project-osrm/osrm-backend"
DATA_DIR="$(cd "$(dirname "$0")" && pwd)/data"
PBF="$DATA_DIR/vietnam-latest.osm.pbf"
mkdir -p "$DATA_DIR"
NAME=vietnam-latest; PROFILE=/opt/car.lua; NEXT="docker compose -f osrm/docker-compose.yml up -d"; ENV="OSRM_BASE_URL=http://127.0.0.1:5000"
if [ "${1:-}" = "motorbike" ]; then
  NAME=vietnam-motorbike; PROFILE=/opt/motorbike.lua
  NEXT="docker compose -f osrm/docker-compose.yml --profile motorbike up -d"; ENV="OSRM_MOTORBIKE_URL=http://127.0.0.1:5001"
fi

if [ ! -f "$PBF" ]; then
  echo "[1/4] Tải bản đồ Việt Nam từ Geofabrik..."
  curl -L -o "$PBF" https://download.geofabrik.de/asia/vietnam-latest.osm.pbf
else
  echo "[1/4] Đã có $PBF, bỏ qua bước tải."
fi
[ "$NAME" = vietnam-latest ] || cp "$PBF" "$DATA_DIR/$NAME.osm.pbf"
echo "[2/4] osrm-extract ($PROFILE)..."
docker run --rm -t -v "$DATA_DIR:/data" -v "$DATA_DIR/../motorbike.lua:/opt/motorbike.lua:ro" "$IMAGE" osrm-extract -p "$PROFILE" "/data/$NAME.osm.pbf"
[ "$NAME" = vietnam-latest ] || rm "$DATA_DIR/$NAME.osm.pbf"
echo "[3/4] osrm-partition..."
docker run --rm -t -v "$DATA_DIR:/data" "$IMAGE" osrm-partition "/data/$NAME.osrm"
echo "[4/4] osrm-customize..."
docker run --rm -t -v "$DATA_DIR:/data" "$IMAGE" osrm-customize "/data/$NAME.osrm"
echo
echo "Xong. Khởi động: $NEXT"
echo "Rồi đặt $ENV trong backend/.env"
