#!/usr/bin/env bash
# Chạy toàn bộ hệ thống bằng một lệnh (macOS / Linux), từ thư mục gốc repo:
#     bash start.sh              # 1 local duy nhất: build frontend rồi chạy backend, mở http://127.0.0.1:8000
#     bash start.sh --dev        # chế độ code frontend: 2 local riêng (backend 8000 + Vite dev 5173, hot-reload)
#     bash start.sh --no-osrm    # bỏ qua OSRM riêng, dùng OSRM_BASE_URL trong backend/.env
#     bash start.sh --no-venv    # dùng Python đang có thay vì môi trường .venv
# Lần đầu tự tạo .venv, cài thư viện backend và frontend (vài phút).
# Ctrl+C để tắt (OSRM chạy nền: docker compose -f osrm/docker-compose.yml down).
set -euo pipefail
cd "$(dirname "$0")"

USE_OSRM=1
USE_VENV=1
DEV_MODE=0
for arg in "$@"; do
  case "$arg" in
    --dev) DEV_MODE=1 ;;
    --no-osrm) USE_OSRM=0 ;;
    --no-venv) USE_VENV=0 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "Không hiểu tham số: $arg (xem bash start.sh --help)"; exit 1 ;;
  esac
done

BACKEND_PORT=8000
FRONTEND_PORT=5173

need() { command -v "$1" >/dev/null 2>&1 || { echo "[LỖI] Chưa cài $1. $2"; exit 1; }; }

# ---------- 1. Python + thư viện backend ----------
if [ "$USE_VENV" = 1 ]; then
  if [ ! -x .venv/bin/python ]; then
    PY_SYS=$(command -v python3.14 || command -v python3 || true)
    [ -n "$PY_SYS" ] || { echo "[LỖI] Chưa cài Python 3.14 (https://www.python.org/downloads/)"; exit 1; }
    echo "[1/4] Tạo môi trường Python .venv bằng $PY_SYS ..."
    "$PY_SYS" -m venv .venv
  fi
  PY=.venv/bin/python
else
  PY=$(command -v python3 || command -v python)
fi

REQ_HASH=$(cksum backend/requirements.txt | cut -d' ' -f1)
STAMP=.venv/.requirements-$REQ_HASH
if [ "$USE_VENV" = 0 ] || [ ! -f "$STAMP" ]; then
  echo "[1/4] Cài thư viện backend (backend/requirements.txt) ..."
  "$PY" -m pip install -q -r backend/requirements.txt
  [ "$USE_VENV" = 1 ] && { rm -f .venv/.requirements-*; touch "$STAMP"; }
else
  echo "[1/4] Thư viện backend đã cài, bỏ qua."
fi

# ---------- 2. Thư viện frontend ----------
need npm "Cài Node.js 20+ (https://nodejs.org)."
if [ ! -d frontend/node_modules ] || [ frontend/package-lock.json -nt frontend/node_modules ]; then
  echo "[2/4] Cài thư viện frontend (npm ci) ..."
  (cd frontend && npm ci --no-audit --no-fund)
else
  echo "[2/4] Thư viện frontend đã cài, bỏ qua."
fi

# ---------- 3. OSRM riêng (nếu đã chạy osrm/prepare_osrm.sh) ----------
if [ "$USE_OSRM" = 1 ] && ls osrm/data/vietnam-latest.osrm* >/dev/null 2>&1; then
  if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
    echo "[3/4] Bật OSRM riêng (docker compose) ..."
    docker compose -f osrm/docker-compose.yml up -d
    export OSRM_BASE_URL=http://127.0.0.1:5000   # chỉ cho lần chạy này, không sửa backend/.env
  else
    echo "[3/4] Có dữ liệu OSRM nhưng Docker chưa chạy: dùng OSRM_BASE_URL trong backend/.env (hoặc máy chủ demo)."
  fi
else
  echo "[3/4] Không dùng OSRM riêng: dùng OSRM_BASE_URL trong backend/.env (hoặc máy chủ demo công cộng)."
fi

# ---------- 4. Chạy hệ thống ----------
# Khoá ký token đăng nhập (xem backend/logistics_ext/core/security.py): để trống thì mỗi lần
# worker --reload khởi động lại (vd. khi sửa code) sẽ sinh khoá mới, đăng xuất toàn bộ phiên đang
# mở. Sinh 1 khoá ngẫu nhiên cho lần chạy `start.sh` này (không ghi vào .env, không dùng lại giữa
# các lần chạy) để tiện phát triển mà không bị tự động đăng xuất liên tục.
export EXT_SECRET="${EXT_SECRET:-$("$PY" -c 'import secrets; print(secrets.token_hex(32))')}"
# Tài khoản nhân viên điều phối có sẵn để thử trang "Duyệt shipper" (chỉ tạo nếu chưa có).
export EXT_STAFF_USER="${EXT_STAFF_USER:-nhanvien}"
export EXT_STAFF_PASSWORD="${EXT_STAFF_PASSWORD:-nhanvien12345}"
echo "      Tài khoản nhân viên demo: $EXT_STAFF_USER / $EXT_STAFF_PASSWORD"

if [ "$DEV_MODE" = 0 ]; then
  # Mặc định: 1 local duy nhất. Build frontend một lần rồi để backend tự phục vụ
  # (backend/logistics_ext/main.py mount frontend/dist nếu thư mục này tồn tại).
  if (exec 3<>"/dev/tcp/127.0.0.1/$BACKEND_PORT") 2>/dev/null; then
    echo "[LỖI] Cổng $BACKEND_PORT đang bị chiếm (có thể backend cũ còn chạy). Tắt nó rồi chạy lại."
    exit 1
  fi

  echo "[4/4] Build frontend (frontend/dist) ..."
  (cd frontend && npm run build)

  echo "Chạy backend + giao diện trên 1 địa chỉ duy nhất: http://127.0.0.1:$BACKEND_PORT  (mở rộng: http://127.0.0.1:$BACKEND_PORT/ext, Ctrl+C để tắt)"
  cd backend && exec "../$PY" -m uvicorn logistics_ext.main:app --port "$BACKEND_PORT"
fi

# ---------- Chế độ --dev: 2 local riêng, có hot-reload cho frontend ----------
for port in $BACKEND_PORT $FRONTEND_PORT; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    echo "[LỖI] Cổng $port đang bị chiếm (có thể backend/frontend cũ còn chạy). Tắt nó rồi chạy lại."
    exit 1
  fi
done

echo "[4/4] (--dev) Chạy backend (http://127.0.0.1:$BACKEND_PORT/docs, giao diện mở rộng http://127.0.0.1:$BACKEND_PORT/ext) và frontend (http://localhost:$FRONTEND_PORT) ..."
(cd backend && exec "../$PY" -m uvicorn logistics_ext.main:app --reload --port $BACKEND_PORT) &
BACKEND_PID=$!
(cd frontend && exec npm run dev -- --port $FRONTEND_PORT --strictPort) &
FRONTEND_PID=$!

cleanup() {
  echo
  echo "Đang tắt backend và frontend ..."
  kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

# Chờ backend sẵn sàng rồi mở trình duyệt
for _ in $(seq 1 60); do
  if "$PY" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:$BACKEND_PORT/health', timeout=1)" 2>/dev/null; then
    echo "Backend đã sẵn sàng. Mở http://localhost:$FRONTEND_PORT  (Ctrl+C để tắt)"
    (command -v xdg-open >/dev/null && xdg-open "http://localhost:$FRONTEND_PORT" >/dev/null 2>&1) ||
      (command -v open >/dev/null && open "http://localhost:$FRONTEND_PORT") || true
    break
  fi
  kill -0 "$BACKEND_PID" 2>/dev/null || { echo "[LỖI] Backend dừng khi khởi động, xem lỗi ở trên."; exit 1; }
  sleep 1
done

wait
