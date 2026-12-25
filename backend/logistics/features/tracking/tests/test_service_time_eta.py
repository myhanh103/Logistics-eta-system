import pytest

from logistics.features.tracking.realtime_eta_service import calculate_realtime_eta_and_risk
from logistics.features.tracking.trip_state_service import TripStateStore, last_completed_stop

NOW = "2026-11-10T08:00:00+07:00"
HERE = (10.7700, 106.7000)
A = {"order_id": "A", "lat": 10.7800, "lng": 106.7000, "service_s": 300.0}
B = {"order_id": "B", "lat": 10.7900, "lng": 106.7000, "service_s": 600.0}


def _eta(stops, monkeypatch, enabled=True, last=None, at=HERE):
    monkeypatch.setenv("ETA_SERVICE_TIME", "1" if enabled else "0")
    return calculate_realtime_eta_and_risk(at[0], at[1], stops, None, NOW, last_completed_stop=last)


def test_last_stop_eta_includes_service_at_stops_before_it(monkeypatch):
    old = _eta([A, B], monkeypatch, enabled=False)
    new = _eta([A, B], monkeypatch)
    assert new["updated_eta_min"] == old["updated_eta_min"]
    assert new["eta_to_last_stop_min"] == pytest.approx(old["eta_to_last_stop_min"] + 5.0, abs=0.1)
    assert any("giao hàng tại các điểm trước" in f for f in new["eta_explanation"]["factors"])


def test_remaining_dwell_added_while_vehicle_still_at_stop(monkeypatch):
    done = {"order_id": "D", "lat": HERE[0], "lng": HERE[1], "service_s": 300.0,
            "completed_at": "2026-11-10T07:58:00+07:00"}
    old = _eta([A, B], monkeypatch, enabled=False, last=done)
    new = _eta([A, B], monkeypatch, last=done)
    assert new["updated_eta_min"] == pytest.approx(old["updated_eta_min"] + 3.0, abs=0.1)
    assert new["eta_to_last_stop_min"] == pytest.approx(old["eta_to_last_stop_min"] + 3.0 + 5.0, abs=0.1)
    assert any("Đang giao hàng" in f for f in new["eta_explanation"]["factors"])


@pytest.mark.parametrize("completed_at,at", [
    ("2026-11-10T07:50:00+07:00", HERE),
    ("2026-11-10T07:58:00+07:00", (10.7750, 106.7000)),
    (None, HERE),
])
def test_no_dwell_after_service_or_after_leaving(monkeypatch, completed_at, at):
    done = {"order_id": "D", "lat": HERE[0], "lng": HERE[1], "service_s": 300.0, "completed_at": completed_at}
    old = _eta([A], monkeypatch, enabled=False, last=done, at=at)
    assert _eta([A], monkeypatch, last=done, at=at)["updated_eta_min"] == old["updated_eta_min"]


def test_missing_or_invalid_service_time_keeps_old_eta(monkeypatch):
    stops = [{**A, "service_s": None}, {**B, "service_s": float("nan")}, {"order_id": "C", "lat": 10.80, "lng": 106.70}]
    old = _eta(stops, monkeypatch, enabled=False)
    new = _eta(stops, monkeypatch)
    assert new["eta_to_last_stop_min"] == old["eta_to_last_stop_min"]


def test_trip_state_records_arrival_time_and_reset_clears_it(monkeypatch):
    monkeypatch.setenv("GPS_OUTLIER_FILTER", "1")
    store = TripStateStore(":memory:")
    store.create_trip("T", "VH", {"lat": 10.7700, "lng": 106.7000}, [dict(A), dict(B)])
    store.process_gps_ping("T", 10.7750, 106.7000, "2026-11-10T08:00:00+07:00")
    res = store.process_gps_ping("T", 10.7800, 106.7000, "2026-11-10T08:02:00+07:00")
    last = last_completed_stop(res["trip"])
    assert last["order_id"] == "A" and last["arrived_at"] == "2026-11-10T08:02:00+07:00" and last["service_s"] == 300.0
    store.reset_trip("T")
    trip = store.get_trip("T")
    assert last_completed_stop(trip) is None and all("arrived_at" not in s for s in trip["stops"])
    store.close()


def test_trip_api_keeps_service_time(monkeypatch):
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    from logistics.features.tracking import trip_replay_service as replay_service
    from logistics.application import create_app
    app = create_app()
    from logistics.features.tracking.trip_state_service import trip_state_service

    client = TestClient(app)
    with patch.object(replay_service, "get_route_with_error_handling", return_value={"success": False, "error": "x"}):
        r = client.post("/api/v1/trips", json={"trip_id": "T_SVC", "depot": {"lat": 10.77, "lng": 106.70},
                                               "stops": [{**{k: A[k] for k in ("order_id", "lat", "lng")}, "service_s": 300}]})
    try:
        assert r.status_code == 201, r.text
        assert trip_state_service.get_trip("T_SVC")["stops"][0]["service_s"] == 300
        bad = client.post("/api/v1/trips", json={"depot": {"lat": 10.77, "lng": 106.70},
                                                 "stops": [{"order_id": "X", "lat": 10.78, "lng": 106.70, "service_s": -1}]})
        assert bad.status_code == 422
    finally:
        trip_state_service.delete_trip("T_SVC")
