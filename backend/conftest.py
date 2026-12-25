import os

os.environ["TRIP_DB_PATH"] = ":memory:"
os.environ["EXT_DB_PATH"] = ":memory:"
os.environ["EXT_DELIVERY_CODE"] = "0"
os.environ["OSRM_CACHE_TTL_S"] = "0"
os.environ.setdefault("OSRM_BASE_URL", "http://127.0.0.1:9")
os.environ.setdefault("ALLOW_INSECURE_DELETE", "1")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _close_stores():
    yield
    from logistics.features.tracking.trip_state_service import trip_state_service
    trip_state_service.close()


@pytest.fixture()
def db():
    from logistics.core.db import reset_db
    d = reset_db(":memory:")
    yield d
    from logistics.features.notifications.notifications import notification_queue
    notification_queue.wait_until_empty(timeout=2)
    d.close()


@pytest.fixture(autouse=True)
def _reset_rate_limiters():
    from logistics.core.ratelimit import code_limiter, geocode_limiter, gps_limiter, place_limiter, login_limiter
    login_limiter.reset()
    gps_limiter.reset()
    code_limiter.reset()
    geocode_limiter.reset()
    place_limiter.reset()
    from logistics.features.delivery_routes.reopt_service import osrm_pause
    osrm_pause.reset()
    yield


@pytest.fixture()
def client(db):
    from logistics.main import app
    return TestClient(app)


PASSWORD = "matkhau-12345"


def _login(client, username):
    r = client.post("/ext/api/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def world(client, db):
    from logistics.features.accounts import service as accounts
    accounts.create_user(db, username="admin1", password=PASSWORD, role="admin", full_name="Admin")
    admin = _login(client, "admin1")
    for name, role, extra in (("nv1", "manager", {}), ("ship1", "shipper", {"vehicle_id": "TRUCK_A"}),
                              ("ship2", "shipper", {"vehicle_id": "TRUCK_B"})):
        r = client.post("/ext/api/users", headers=admin, json={"username": name, "password": PASSWORD, "role": role,
                                                              "full_name": name.upper(), **extra})
        assert r.status_code == 201, r.text
    db.execute("UPDATE users SET must_change_password = 0")
    for name in ("kh1", "kh2"):
        r = client.post("/ext/api/auth/register", json={"username": name, "password": PASSWORD, "full_name": name.upper()})
        assert r.status_code == 201, r.text
    h = {n: _login(client, n) for n in ("nv1", "ship1", "ship2", "kh1", "kh2")}
    h["admin"] = admin
    for s in client.get("/ext/api/shippers", headers=h["nv1"]).json():
        give_vehicle(client, h, s["shipper_id"], f"XE-{s['vehicle_id']}")
    return h


def free_shipper(client, h, shipper_id):
    for v in client.get("/ext/api/vehicles", headers=h["nv1"]).json():
        if v["assigned_shipper_id"] == shipper_id:
            assert client.post(f"/ext/api/vehicles/{v['vehicle_id']}/unassign", headers=h["nv1"]).status_code == 200


def give_vehicle(client, h, shipper_id, plate, vehicle_type="VAN", capacity_kg=None):
    free_shipper(client, h, shipper_id)
    r = client.post("/ext/api/vehicles", headers=h["nv1"],
                    json={"plate_number": plate, "vehicle_type": vehicle_type, "capacity_kg": capacity_kg})
    assert r.status_code == 201, r.text
    v = r.json()
    assert client.post(f"/ext/api/vehicles/{v['vehicle_id']}/assign", headers=h["nv1"],
                       json={"shipper_id": shipper_id}).status_code == 200
    return v
