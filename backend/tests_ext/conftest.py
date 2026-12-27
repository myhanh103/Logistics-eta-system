import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
for p in (BACKEND, BACKEND / "src"):
    sys.path.insert(0, str(p))

os.environ["TRIP_DB_PATH"] = ":memory:"
os.environ.setdefault("OSRM_BASE_URL", "http://127.0.0.1:9")   # OSRM tắt: hệ thống dùng ETA dự phòng
os.environ["OSRM_CACHE_TTL_S"] = "0"
os.environ["EXT_DB_PATH"] = ":memory:"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _close_stores():
    yield
    from app.services.trip_state_service import trip_state_service
    trip_state_service.close()


@pytest.fixture()
def db():
    from logistics_ext.core.db import reset_db
    d = reset_db(":memory:")
    yield d
    from logistics_ext.services.notifications import notification_queue
    notification_queue.wait_until_empty(timeout=2)  # tránh job của test này chạy đè sang DB test sau
    d.close()


@pytest.fixture(autouse=True)
def _reset_rate_limiters():
    """Mỗi test bắt đầu với bộ đếm rate-limit sạch, không bị ảnh hưởng bởi test chạy trước đó."""
    from logistics_ext.core.ratelimit import gps_limiter, login_limiter
    login_limiter.reset()
    gps_limiter.reset()
    yield


@pytest.fixture()
def client(db):
    from logistics_ext.main import app
    return TestClient(app)


PASSWORD = "matkhau-12345"


def _login(client, username):
    r = client.post("/ext/api/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def world(client, db):
    """Một admin, một nhân viên, hai shipper, hai khách hàng."""
    from logistics_ext.services import accounts
    accounts.create_user(db, username="admin1", password=PASSWORD, role="admin", full_name="Admin")
    admin = _login(client, "admin1")
    for name, role, extra in (("nv1", "staff", {}), ("ship1", "shipper", {"vehicle_id": "TRUCK_A"}),
                              ("ship2", "shipper", {"vehicle_id": "TRUCK_B"})):
        r = client.post("/ext/api/users", headers=admin, json={"username": name, "password": PASSWORD, "role": role,
                                                              "full_name": name.upper(), **extra})
        assert r.status_code == 201, r.text
    for name in ("kh1", "kh2"):
        r = client.post("/ext/api/auth/register", json={"username": name, "password": PASSWORD, "full_name": name.upper()})
        assert r.status_code == 201, r.text
    h = {n: _login(client, n) for n in ("nv1", "ship1", "ship2", "kh1", "kh2")}
    h["admin"] = admin
    return h
