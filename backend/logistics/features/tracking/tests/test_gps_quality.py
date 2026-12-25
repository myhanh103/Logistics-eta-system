import pytest

from logistics.features.tracking.trip_state_service import TripStateStore

DEPOT = {"lat": 10.7700, "lng": 106.7000}


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setenv("GPS_OUTLIER_FILTER", "1")
    monkeypatch.setenv("STOP_ARRIVAL_DISAMBIGUATION", "1")
    s = TripStateStore(":memory:")
    yield s
    s.close()


def _trip(store, stops, trip_id="T1"):
    store.create_trip(trip_id, "VH", DEPOT, stops)
    return trip_id


def _ts(sec: int) -> str:
    return f"2026-11-02T08:{sec // 60:02d}:{sec % 60:02d}+07:00"


FAR_STOP = [{"order_id": "A", "lat": 10.8000, "lng": 106.7000}]


def test_null_island_is_ignored_and_does_not_move_vehicle(store):
    tid = _trip(store, FAR_STOP)
    store.process_gps_ping(tid, 10.7702, 106.7000, _ts(0))
    res = store.process_gps_ping(tid, 0.0, 0.0, _ts(5))
    assert res["ignored"] and res["reason"] == "gps_null_island"
    assert store.get_trip(tid)["last_location"] == {"lat": 10.7702, "lng": 106.7000}


def test_null_island_even_as_first_ping(store):
    tid = _trip(store, FAR_STOP)
    assert store.process_gps_ping(tid, 0.0, 0.0, _ts(0))["reason"] == "gps_null_island"


def test_jump_is_ignored_and_cannot_complete_a_stop(store):
    tid = _trip(store, FAR_STOP)
    store.process_gps_ping(tid, 10.7702, 106.7000, _ts(0))
    res = store.process_gps_ping(tid, 10.8001, 106.7000, _ts(5))
    assert res["ignored"] and res["reason"] == "gps_outlier_jump"
    assert res["arrived_stops"] == [] and res["next_stop"]["order_id"] == "A"
    assert not store.process_gps_ping(tid, 10.7704, 106.7000, _ts(10)).get("ignored")


def test_plausible_move_after_long_gps_gap_is_accepted(store):
    tid = _trip(store, FAR_STOP)
    store.process_gps_ping(tid, 10.7702, 106.7000, _ts(0))
    assert not store.process_gps_ping(tid, 10.7900, 106.7000, _ts(480)).get("ignored")


def test_consistent_points_reanchor_instead_of_locking_trip(store):
    tid = _trip(store, FAR_STOP)
    store.process_gps_ping(tid, 10.7300, 106.7000, _ts(0))
    assert store.process_gps_ping(tid, 10.7702, 106.7000, _ts(5))["ignored"]
    assert store.process_gps_ping(tid, 10.7704, 106.7000, _ts(10))["ignored"]
    res = store.process_gps_ping(tid, 10.7706, 106.7000, _ts(15))
    assert not res.get("ignored")
    assert store.get_trip(tid)["last_location"] == {"lat": 10.7706, "lng": 106.7000}
    assert "gps_rejected_recent" not in store.get_trip(tid)


def test_reset_trip_clears_rejected_points(store):
    tid = _trip(store, FAR_STOP)
    store.process_gps_ping(tid, 10.7702, 106.7000, _ts(0))
    store.process_gps_ping(tid, 10.8001, 106.7000, _ts(5))
    assert store.get_trip(tid).get("gps_rejected_recent")
    store.reset_trip(tid)
    assert "gps_rejected_recent" not in store.get_trip(tid)


def test_filter_can_be_disabled(store, monkeypatch):
    monkeypatch.setenv("GPS_OUTLIER_FILTER", "0")
    tid = _trip(store, FAR_STOP)
    store.process_gps_ping(tid, 10.7702, 106.7000, _ts(0))
    assert not store.process_gps_ping(tid, 0.0, 0.0, _ts(5)).get("ignored")


CLOSE_STOPS = [{"order_id": "A", "lat": 10.7800, "lng": 106.7000},
               {"order_id": "B", "lat": 10.7800, "lng": 106.7012}]


def _drive_to_a(store, tid):
    store.process_gps_ping(tid, 10.7750, 106.7000, _ts(0))
    return store.process_gps_ping(tid, 10.7800, 106.7000, _ts(60))


def test_vehicle_at_stop_a_does_not_complete_nearby_stop_b(store):
    tid = _trip(store, CLOSE_STOPS)
    res = _drive_to_a(store, tid)
    assert res["arrived_stops"] == ["A"] and res["next_stop"]["order_id"] == "A"
    res = store.process_gps_ping(tid, 10.78001, 106.70001, _ts(180))
    assert res["arrived_stops"] == ["A"]
    res = store.process_gps_ping(tid, 10.7800, 106.7011, _ts(200))
    assert res["arrived_stops"] == ["A", "B"]


def test_co_located_stops_still_complete_together(store):
    tid = _trip(store, [{"order_id": "A", "lat": 10.7800, "lng": 106.7000},
                        {"order_id": "B", "lat": 10.7801, "lng": 106.7001}])
    assert _drive_to_a(store, tid)["arrived_stops"] == ["A", "B"]


def test_stop_near_depot_not_completed_while_vehicle_still_at_depot(store):
    tid = _trip(store, [{"order_id": "A", "lat": 10.7710, "lng": 106.7000}])
    res = store.process_gps_ping(tid, 10.7700, 106.7000, _ts(0))
    assert res["arrived_stops"] == []
    assert store.process_gps_ping(tid, 10.7709, 106.7000, _ts(30))["arrived_stops"] == ["A"]


def test_disambiguation_can_be_disabled(store, monkeypatch):
    monkeypatch.setenv("STOP_ARRIVAL_DISAMBIGUATION", "0")
    tid = _trip(store, CLOSE_STOPS)
    assert _drive_to_a(store, tid)["arrived_stops"] == ["A", "B"]


def test_api_ignores_outlier_with_clear_message(monkeypatch):
    from fastapi.testclient import TestClient

    from logistics.application import create_app
    app = create_app()
    from logistics.features.tracking.trip_state_service import trip_state_service

    monkeypatch.setenv("GPS_OUTLIER_FILTER", "1")
    client = TestClient(app)
    trip_state_service.delete_trip("T_GPS_Q")
    trip_state_service.create_trip("T_GPS_Q", "VH", DEPOT, FAR_STOP)
    try:
        ok = client.post("/api/v1/gps/ingest", json={"trip_id": "T_GPS_Q", "lat": 10.7702, "lng": 106.7000,
                                                     "timestamp": _ts(0)})
        assert ok.status_code == 200 and not ok.json()["ignored"]
        bad = client.post("/api/v1/gps/ingest", json={"trip_id": "T_GPS_Q", "lat": 10.8001, "lng": 106.7000,
                                                      "timestamp": _ts(5)})
        body = bad.json()
        assert bad.status_code == 200 and body["ignored"] and body["reason"] == "gps_outlier_jump"
        assert "nhảy" in body["message"] and body["completed_stops"] == []
        assert body["current_location"] == {"lat": 10.7702, "lng": 106.7000}
    finally:
        trip_state_service.delete_trip("T_GPS_Q")
