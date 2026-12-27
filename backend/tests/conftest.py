import os
import sys

import pytest

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
sys.path.insert(0, os.path.normpath(SRC))

# Test không ghi vào backend/data/trips.db: trạng thái chuyến chỉ giữ trong RAM
os.environ["TRIP_DB_PATH"] = ":memory:"
# Cô lập test khỏi mạng OSRM công cộng mặc định
os.environ.setdefault("OSRM_BASE_URL", "http://127.0.0.1:9")
# Tắt cache OSRM để mỗi test thấy đúng phản hồi của máy chủ giả (test cache bật lại riêng)
os.environ["OSRM_CACHE_TTL_S"] = "0"
# Cho phép DELETE /trips/{id} không cần API_KEY trong môi trường test (test xác thực sẽ tắt riêng)
os.environ.setdefault("ALLOW_INSECURE_DELETE", "1")


@pytest.fixture(scope="session", autouse=True)
def _close_trip_state_db():
    yield
    from app.services.trip_state_service import trip_state_service
    trip_state_service.close()
