import pytest

from delivery_flow import DEPOT, confirmed, iso, make_route

STOP = {"order_id": "X1", "lat": 10.78, "lng": 106.70}
TRIP = {"trip_id": "G_1", "depot": DEPOT, "stops": [STOP]}
GPS = {"trip_id": "G_1", "lat": 10.7769, "lng": 106.7009, "timestamp": "2026-12-01T10:00:00+07:00"}
COMPARE = {"origin": {"lat": 10.77, "lng": 106.70}, "destination": {"lat": 10.78, "lng": 106.71}}
MULTI = {"depot": DEPOT, "stops": [STOP]}

WRITES = [
    ("post", "/api/v1/gps/ingest", GPS),
    ("post", "/api/v1/trips", TRIP),
    ("delete", "/api/v1/trips/G_1", None),
    ("post", "/api/v1/trips/G_1/reset", None),
    ("post", "/api/v1/trips/G_1/stops/X1/deliver", None),
    ("post", "/api/v1/routes/compare", COMPARE),
    ("post", "/api/v1/routes/multistop", MULTI),
]


def call(client, method, url, body, headers=None):
    return client.request(method.upper(), url, json=body, headers=headers)


@pytest.mark.parametrize("method,url,body", WRITES)
def test_v1_write_without_token_is_401(client, method, url, body):
    assert call(client, method, url, body).status_code == 401
    assert call(client, method, url, body, {"Authorization": "Bearer rac"}).status_code == 401


def test_v1_reads_without_trip_data_stay_open(client):
    assert client.get("/api/v1/trips").status_code == 401
    assert client.get("/api/v1/model/metrics").status_code != 401
    assert client.get("/health").status_code == 200


@pytest.mark.parametrize("who", ["admin", "nv1", "ship1", "kh1"])
def test_v1_write_with_any_role_token_passes_as_before(client, world, monkeypatch, who):
    monkeypatch.setenv("ALLOW_INSECURE_DELETE", "1")
    h, tid = world[who], f"G_{who}"
    assert client.post("/api/v1/trips", json={**TRIP, "trip_id": tid}, headers=h).status_code == 201
    assert client.post("/api/v1/gps/ingest", json={**GPS, "trip_id": tid}, headers=h).status_code == 200
    assert client.post(f"/api/v1/trips/{tid}/reset", headers=h).status_code == 200
    assert client.post(f"/api/v1/trips/{tid}/stops/X1/deliver", headers=h).status_code == 200
    assert client.delete(f"/api/v1/trips/{tid}", headers=h).status_code == 204


def test_adapter_ingest_gps_works_without_http(db):
    from logistics.features.tracking import eta_gateway as legacy
    legacy.create_trip("AD_1", "TRUCK_A", DEPOT, [STOP])
    legacy.ingest_gps(trip_id="AD_1", device_id="D", lat=10.7769, lng=106.7009, speed_kmh=None, timestamp=iso())
    legacy.delete_trip("AD_1")


def test_v1_write_to_ext_managed_trip_is_409(client, world):
    a, b = confirmed(client, world), confirmed(client, world, user="kh2", lat=10.79, lng=106.71)
    tid = make_route(client, world, [a, b])["trip_id"]
    h = world["admin"]
    for method, url, body in (
        ("post", "/api/v1/gps/ingest", {**GPS, "trip_id": tid}),
        ("post", f"/api/v1/trips/{tid}/reset", None),
        ("post", f"/api/v1/trips/{tid}/stops/{a['order_code']}/deliver", None),
        ("delete", f"/api/v1/trips/{tid}", None),
    ):
        r = call(client, method, url, body, h)
        assert r.status_code == 409, (url, r.text)
        assert "/ext/api" in r.json()["detail"]
    assert client.get(f"/api/v1/trips/{tid}/status", headers=world["nv1"]).status_code == 200
