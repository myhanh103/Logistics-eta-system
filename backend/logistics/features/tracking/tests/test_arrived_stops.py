import pytest

from logistics.features.tracking import realtime_eta_service as R
from logistics.features.tracking.realtime_eta_service import (
    calculate_realtime_eta_and_risk, haversine_km, observed_fallback_speed_kmh,
)
from logistics.features.tracking.trip_state_service import (
    TripStateStore, apply_stop_outcome, eta_stops, last_completed_stop,
)

DEPOT = {"lat": 10.7700, "lng": 106.7000}
A = {"order_id": "A", "lat": 10.7790, "lng": 106.7020, "service_s": 600.0}
B = {"order_id": "B", "lat": 10.8060, "lng": 106.7000, "service_s": 300.0}


def _store():
    store = TripStateStore(":memory:")
    store.create_trip("T", "VH", DEPOT, [A, B])
    return store


def test_drive_by_marks_arrived_not_completed():
    store = _store()
    res = store.process_gps_ping("T", 10.7800, 106.7020, "2026-11-10T08:10:00+07:00")
    stop = res["trip"]["stops"][0]
    assert stop["status"] == "ARRIVED" and stop["arrived_at"] == "2026-11-10T08:10:00+07:00"
    assert "completed_at" not in stop
    assert res["completed_stops"] == [] and res["arrived_stops"] == ["A"]
    assert res["next_stop"]["order_id"] == "A"
    res = store.process_gps_ping("T", 10.7795, 106.7020, "2026-11-10T08:11:00+07:00")
    assert res["trip"]["stops"][0]["status"] == "ARRIVED" and res["arrived_stops"] == ["A"]


def test_arrived_stop_stays_in_eta_while_vehicle_is_there_and_dropped_after_it_leaves():
    store = _store()
    trip = store.process_gps_ping("T", 10.7790, 106.7020, "2026-11-10T08:10:00+07:00")["trip"]
    assert [s["order_id"] for s in eta_stops(trip, 10.7790, 106.7020)] == ["A", "B"]
    res = store.process_gps_ping("T", 10.7850, 106.7010, "2026-11-10T08:20:00+07:00")
    assert res["trip"]["stops"][0]["status"] == "ARRIVED"
    assert [s["order_id"] for s in eta_stops(res["trip"], 10.7850, 106.7010)] == ["B"]
    assert res["next_stop"]["order_id"] == "B"


def test_eta_counts_remaining_service_of_arrived_current_stop_once():
    arrived = {**A, "status": "ARRIVED", "arrived_at": "2026-11-10T08:10:00+07:00"}
    now = "2026-11-10T08:12:00+07:00"
    res = calculate_realtime_eta_and_risk(A["lat"], A["lng"], [arrived, {**B, "status": "PENDING"}], None, now)
    assert res["stop_etas"][0]["order_id"] == "A"
    assert res["updated_eta_min"] == pytest.approx(8.0, abs=0.3)
    drive_ab = haversine_km(A["lat"], A["lng"], B["lat"], B["lng"]) * R.ROAD_FACTOR / R.FALLBACK_SPEED_KMH * 60
    assert res["eta_to_last_stop_min"] == pytest.approx(8.0 + drive_ab, abs=0.3)
    assert res["stop_etas"][1]["eta_min"] == pytest.approx(res["eta_to_last_stop_min"], abs=0.11)
    assert any("Đang giao hàng tại điểm hiện tại" in f for f in res["eta_explanation"]["factors"])


def test_confirm_completes_stop_and_trip_only_after_all_open_stops_done():
    store = _store()
    store.process_gps_ping("T", 10.7790, 106.7020, "2026-11-10T08:10:00+07:00")
    trip = store.get_trip("T")
    assert apply_stop_outcome(trip, "A", "COMPLETED", "2026-11-10T08:15:00+07:00")
    a = trip["stops"][0]
    assert a["status"] == "COMPLETED" and a["completed_at"] == "2026-11-10T08:15:00+07:00"
    assert a["arrived_at"] == "2026-11-10T08:10:00+07:00"
    assert last_completed_stop(trip)["order_id"] == "A"
    assert trip["status"] != "COMPLETED"
    assert not apply_stop_outcome(trip, "A", "FAILED", "2026-11-10T08:16:00+07:00")
    assert apply_stop_outcome(trip, "B", "FAILED", "2026-11-10T08:40:00+07:00")
    assert trip["stops"][1]["completed_at"] == "2026-11-10T08:40:00+07:00"
    assert trip["status"] == "COMPLETED"


def test_cancelled_stop_gets_no_completed_at():
    trip = _store().get_trip("T")
    assert apply_stop_outcome(trip, "B", "CANCELLED", "2026-11-10T08:40:00+07:00")
    assert "completed_at" not in trip["stops"][1]


def test_failed_stop_counts_in_observed_pace_distance():
    C = {"order_id": "C", "lat": 10.7880, "lng": 106.7150, "service_s": 0.0}
    D = {"order_id": "D", "lat": 10.8060, "lng": 106.7000, "service_s": 0.0}
    base = {"depot": DEPOT, "departed_at": "2026-11-10T08:00:00+07:00"}
    only_done = observed_fallback_speed_kmh({**base, "stops": [
        {**C, "status": "COMPLETED", "completed_at": "2026-11-10T08:06:00+07:00"},
        {**D, "status": "FAILED"}]})
    with_failed = observed_fallback_speed_kmh({**base, "stops": [
        {**C, "status": "FAILED", "completed_at": "2026-11-10T08:06:00+07:00"},
        {**D, "status": "COMPLETED", "completed_at": "2026-11-10T08:12:00+07:00"}]})
    without_failed = observed_fallback_speed_kmh({**base, "stops": [
        {**C, "status": "CANCELLED"},
        {**D, "status": "COMPLETED", "completed_at": "2026-11-10T08:12:00+07:00"}]})
    assert with_failed > without_failed
    assert only_done is not None
    assert observed_fallback_speed_kmh({**base, "stops": [
        {**C, "status": "FAILED", "completed_at": "2026-11-10T08:06:00+07:00"}, {**D, "status": "PENDING"}]}) is not None


def test_pace_uses_arrival_time_not_confirm_time():
    trip = {"depot": DEPOT, "departed_at": "2026-11-10T08:00:00+07:00", "stops": [
        {**A, "status": "COMPLETED", "arrived_at": "2026-11-10T08:05:00+07:00", "completed_at": "2026-11-10T08:15:00+07:00"},
        {**B, "status": "PENDING"}]}
    early = observed_fallback_speed_kmh(trip)
    trip["stops"][0].pop("arrived_at")
    assert early > observed_fallback_speed_kmh(trip)


def test_v1_trip_not_completed_while_last_stop_only_arrived():
    from fastapi.testclient import TestClient

    from logistics.application import create_app
    app = create_app()
    from logistics.features.tracking.trip_state_service import trip_state_service
    client = TestClient(app)
    trip_state_service.delete_trip("ARR_1")
    r = client.post("/api/v1/trips", json={"trip_id": "ARR_1", "vehicle_id": "VH",
                                           "depot": DEPOT, "stops": [{"order_id": "A", "lat": A["lat"], "lng": A["lng"]}]})
    assert r.status_code in (200, 201), r.text
    r = client.post("/api/v1/gps/ingest", json={"trip_id": "ARR_1", "device_id": "VH", "lat": A["lat"], "lng": A["lng"],
                                                "timestamp": "2026-11-10T08:10:00+07:00"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["completed_stops"] == [] and body["arrived_stops"] == ["A"] and body["next_stop_id"] == "A"
    st = client.get("/api/v1/trips/ARR_1/status").json()
    assert st["status"] == "IN_TRANSIT" and st["arrived_stops"] == ["A"] and st["remaining_stops"] == ["A"]
    assert st["current_next_stop"] == "A"
    trip_state_service.delete_trip("ARR_1")


def test_v1_deliver_stop_confirms_arrived_stop_and_completes_trip():
    from fastapi.testclient import TestClient

    from logistics.application import create_app
    app = create_app()
    from logistics.features.tracking.trip_state_service import trip_state_service
    client = TestClient(app)
    trip_state_service.delete_trip("ARR_2")
    stops = [{"order_id": "A", "lat": A["lat"], "lng": A["lng"]}, {"order_id": "B", "lat": B["lat"], "lng": B["lng"]}]
    assert client.post("/api/v1/trips", json={"trip_id": "ARR_2", "depot": DEPOT, "stops": stops}).status_code == 201
    client.post("/api/v1/gps/ingest", json={"trip_id": "ARR_2", "lat": A["lat"], "lng": A["lng"],
                                            "timestamp": "2026-11-10T08:10:00+07:00"})
    url = "/api/v1/trips/ARR_2/stops/{}/deliver"
    assert client.post(url.format("NOPE")).status_code == 404
    assert client.post("/api/v1/trips/NOPE/stops/A/deliver").status_code == 404
    r = client.post(url.format("A"))
    assert r.status_code == 200 and r.json()["stops_completed"] == 1 and r.json()["status"] == "IN_TRANSIT"
    trip = trip_state_service.get_trip("ARR_2")
    assert trip["stops"][0]["status"] == "COMPLETED" and trip["stops"][0]["completed_at"] and trip["eta_stale"]
    assert client.post(url.format("A")).status_code == 409
    r = client.post(url.format("B"))
    assert r.status_code == 200 and r.json()["status"] == "COMPLETED"
    st = client.get("/api/v1/trips/ARR_2/status").json()
    assert st["completed_stops"] == ["A", "B"] and st["remaining_stops"] == []
    trip_state_service.delete_trip("ARR_2")
