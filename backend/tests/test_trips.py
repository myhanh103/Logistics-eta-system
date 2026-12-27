"""
Tạo chuyến từ kết quả giao nhiều điểm, lưu SQLite, đặt lại và phát lại (GPS mô phỏng).
OSRM được thay bằng dữ liệu giả để test chạy không cần mạng.
"""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import app.services.trip_replay_service as replay_service
from app.main import app
from app.services.trip_replay_service import replay_points
from app.services.trip_state_service import TripStateStore, trip_state_service

client = TestClient(app)

DEPOT = {"lat": 10.7691, "lng": 106.7064}
STOPS = [
    {"order_id": "A1", "lat": 10.7760, "lng": 106.7062},
    {"order_id": "A2", "lat": 10.7843, "lng": 106.7064, "deadline": "2026-12-01T18:00:00+07:00"},
]
# Đường giả kho -> A1 -> A2 (lệch đường một chút so với tọa độ điểm giao)
FAKE_GEOMETRY = {"type": "LineString", "coordinates": [
    [106.7064, 10.7691], [106.7066, 10.7725], [106.7063, 10.7759],
    [106.7066, 10.7800], [106.7065, 10.7842],
]}
FAKE_OSRM = {"success": True, "routes": [{"distance": 1700.0, "duration": 300.0, "geometry": FAKE_GEOMETRY}]}


@pytest.fixture(autouse=True)
def fake_osrm():
    with patch.object(replay_service, "get_route_with_error_handling", return_value=FAKE_OSRM):
        yield
    for trip_id in ("TRIP_TEST", "TRIP_TEST_2"):
        trip_state_service.delete_trip(trip_id)


def _create(trip_id="TRIP_TEST", **extra):
    return client.post("/api/v1/trips", json={"trip_id": trip_id, "depot": DEPOT, "stops": STOPS, **extra})


def test_create_trip_then_status():
    res = _create()
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["trip_id"] == "TRIP_TEST"
    assert body["status"] == "PLANNED" and body["stops_total"] == 2
    assert body["planned_source"] == "OSRM" and body["planned_distance_km"] == 1.7

    status = client.get("/api/v1/trips/TRIP_TEST/status").json()
    assert status["remaining_stops"] == ["A1", "A2"]
    assert status["planned_geometry"] == FAKE_GEOMETRY
    assert status["last_known_location"] == DEPOT
    assert any(t["trip_id"] == "TRIP_TEST" for t in client.get("/api/v1/trips").json())


def test_create_trip_auto_id_and_errors():
    res = client.post("/api/v1/trips", json={"depot": DEPOT, "stops": STOPS})
    assert res.status_code == 201
    trip_state_service.delete_trip(res.json()["trip_id"])

    assert _create().status_code == 201
    assert _create().status_code == 409                                   # trùng mã chuyến
    dup = client.post("/api/v1/trips", json={"trip_id": "TRIP_TEST_2", "depot": DEPOT,
                                             "stops": [STOPS[0], STOPS[0]]})
    assert dup.status_code == 422                                         # trùng mã đơn
    bad = client.post("/api/v1/trips", json={"trip_id": "TRIP_TEST_2", "depot": DEPOT,
                                             "stops": [{**STOPS[0], "deadline": "18h"}]})
    assert bad.status_code == 422
    assert client.post("/api/v1/trips", json={"depot": DEPOT, "stops": []}).status_code == 422


def test_osrm_down_uses_straight_line():
    with patch.object(replay_service, "get_route_with_error_handling",
                      return_value={"success": False, "error": "timeout"}):
        body = _create().json()
    assert body["planned_source"] == "FALLBACK_STRAIGHT_LINE"
    geometry = trip_state_service.get_trip("TRIP_TEST")["planned_geometry"]
    assert len(geometry["coordinates"]) == 3


def test_replay_points_reach_every_stop_in_order():
    points = replay_points(FAKE_GEOMETRY, STOPS, step_m=100)
    stop_hits = [p["stop_order_id"] for p in points if p["stop_order_id"]]
    assert stop_hits == ["A1", "A2"]
    assert points[0]["distance_m"] == 0
    # ~100 m mỗi bước; vòng ra điểm giao rồi quay lại đường có thể dài hơn chút
    assert all(p["distance_m"] <= 150 for p in points)
    assert replay_points({"coordinates": []}, STOPS) == []


def test_replay_point_count_is_capped():
    long_line = {"coordinates": [[106.70, 10.70], [106.70, 10.90]]}   # ~22 km
    points = replay_points(long_line, [], step_m=50)
    assert len(points) <= replay_service.MAX_REPLAY_POINTS + 2


def test_replay_then_gps_completes_trip():
    _create()
    replay = client.get("/api/v1/trips/TRIP_TEST/replay?step_m=100").json()
    assert replay["simulated"] is True

    for i, p in enumerate(replay["points"]):
        res = client.post("/api/v1/gps/ingest", json={
            "trip_id": "TRIP_TEST", "lat": p["lat"], "lng": p["lng"], "speed_kmh": 25,
            "timestamp": f"2026-12-01T17:{i // 60:02d}:{i % 60:02d}+07:00",
        })
        assert res.status_code == 200, res.text

    status = client.get("/api/v1/trips/TRIP_TEST/status").json()
    assert status["status"] == "COMPLETED"
    assert status["completed_stops"] == ["A1", "A2"]

    # Đặt lại: mọi điểm chưa giao, phát lại được từ đầu (không bị chặn timestamp cũ)
    reset = client.post("/api/v1/trips/TRIP_TEST/reset").json()
    assert reset["status"] == "PLANNED" and reset["stops_completed"] == 0
    again = client.post("/api/v1/gps/ingest", json={
        "trip_id": "TRIP_TEST", "lat": DEPOT["lat"], "lng": DEPOT["lng"], "speed_kmh": 25,
        "timestamp": "2026-12-01T08:00:00+07:00"})
    assert again.status_code == 200


def test_sample_trip_gets_planned_route_on_replay():
    res = client.get("/api/v1/trips/TRIP_101/replay")
    assert res.status_code == 200
    assert res.json()["points"]
    assert client.get("/api/v1/trips/NOPE/replay").status_code == 404
    assert client.post("/api/v1/trips/NOPE/reset").status_code == 404
    assert client.delete("/api/v1/trips/NOPE").status_code == 404


def test_state_survives_restart(tmp_path):
    db = str(tmp_path / "trips.db")
    store = TripStateStore(db)
    store.create_trip("TRIP_X", "TRUCK_9", DEPOT, [dict(STOPS[0])])
    store.process_gps_ping("TRIP_X", STOPS[0]["lat"], STOPS[0]["lng"], "2026-12-01T10:00:00+07:00")
    store.save(store.get_trip("TRIP_X"))
    store.close()

    reopened = TripStateStore(db)        # như khởi động lại backend
    trip = reopened.get_trip("TRIP_X")
    assert trip["vehicle_id"] == "TRUCK_9"
    assert trip["stops"][0]["status"] == "COMPLETED"
    assert trip["last_timestamp"] == "2026-12-01T10:00:00+07:00"
    assert reopened.get_trip("TRIP_101") is not None   # chuyến mẫu luôn có
    assert reopened.delete_trip("TRIP_X")
    reopened.close()
    verify = TripStateStore(db)
    try:
        assert verify.get_trip("TRIP_X") is None
    finally:
        verify.close()


def test_relative_db_path_is_under_backend(tmp_path, monkeypatch):
    import app.services.trip_state_service as tss
    monkeypatch.setattr(tss, "DEFAULT_DB_PATH", tmp_path / "data" / "trips.db")
    store = TripStateStore("other/trips.db")
    try:
        assert store.db_path == str(tmp_path / "other" / "trips.db")
    finally:
        store.close()
