from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from logistics.features.tracking import realtime_eta_service as rt
from logistics.application import create_app
app = create_app()

client = TestClient(app)

STOPS = [
    {"order_id": "A", "lat": 10.7843, "lng": 106.7064, "status": "PENDING"},
    {"order_id": "B", "lat": 10.8021, "lng": 106.6438, "status": "PENDING"},
]


def fake_osrm(first_km=1.2, first_min=3.0, total_km=9.0, total_min=18.0):
    return {
        "success": True,
        "routes": [{
            "distance": total_km * 1000,
            "duration": total_min * 60,
            "legs": [
                {"distance": first_km * 1000, "duration": first_min * 60},
                {"distance": (total_km - first_km) * 1000, "duration": (total_min - first_min) * 60},
            ],
            "geometry": {"type": "LineString", "coordinates": [[106.70, 10.77], [106.71, 10.78], [106.64, 10.80]]},
        }],
    }


def run(stops=STOPS, timestamp="2026-12-01T17:30:00+07:00", speed=30.0, osrm=None):
    with patch.object(rt, "get_route_with_error_handling", return_value=osrm or fake_osrm()):
        return rt.calculate_realtime_eta_and_risk(10.7769, 106.7009, stops, speed, timestamp)


def test_uses_ml_model_and_osrm_legs():
    res = run()
    assert res["source"] == rt.SOURCE_ML
    assert res["remaining_distance_km"] == 1.2
    assert res["remaining_total_distance_km"] == 9.0
    assert res["updated_eta_min"] > 3.0
    assert res["eta_to_last_stop_min"] > res["updated_eta_min"]
    assert res["remaining_geometry"]["type"] == "LineString"


def test_eta_depends_on_time_of_day():
    rush = run(timestamp="2026-12-01T17:30:00+07:00")
    night = run(timestamp="2026-12-01T03:00:00+07:00")
    assert rush["updated_eta_min"] > night["updated_eta_min"]


def test_utc_timestamp_is_vietnam_time():
    assert run(timestamp="2026-12-01T10:30:00Z")["updated_eta_min"] == run()["updated_eta_min"]


def test_eta_follows_remaining_distance():
    near = run(osrm=fake_osrm(first_km=0.9, first_min=2.0))
    far = run(osrm=fake_osrm(first_km=6.0, first_min=12.0, total_km=12.0, total_min=24.0))
    assert far["updated_eta_min"] > 2 * near["updated_eta_min"]


def test_falls_back_to_osrm_time_when_model_unavailable():
    with patch.object(rt, "predict_with_checks", return_value=(None, {})):
        res = run()
    assert res["source"] == rt.SOURCE_OSRM
    assert res["updated_eta_min"] == 3.0
    assert res["eta_to_last_stop_min"] == 18.0


def test_falls_back_to_haversine_when_osrm_down():
    res = run(osrm={"success": False, "error": "offline"})
    assert res["source"] == rt.SOURCE_FALLBACK
    expected_km = rt.haversine_km(10.7769, 106.7009, 10.7843, 106.7064) * rt.ROAD_FACTOR
    assert res["remaining_distance_km"] == pytest.approx(expected_km, abs=0.01)
    assert res["remaining_geometry"]["coordinates"][0] == [106.7009, 10.7769]


def test_slow_speed_adds_penalty():
    normal, slow = run(speed=30.0), run(speed=5.0)
    assert slow["traffic_delay_warning"] is True
    assert slow["updated_eta_min"] == pytest.approx(normal["updated_eta_min"] + rt.SLOW_PENALTY_MIN, abs=0.11)


@pytest.mark.parametrize("deadline,expected", [
    ("2026-12-01T19:00:00+07:00", "on_time"),
    ("2026-12-01T17:32:00+07:00", "late"),
])
def test_delay_risk_uses_deadline(deadline, expected):
    stops = [{**STOPS[0], "deadline": deadline}, STOPS[1]]
    assert run(stops=stops)["delay_risk"] == expected


def test_delay_risk_at_risk_near_deadline():
    eta = run()["updated_eta_min"]
    minutes = 30 + eta + 2
    deadline = f"2026-12-01T{17 + int(minutes // 60):02d}:{int(minutes % 60):02d}:00+07:00"
    stops = [{**STOPS[0], "deadline": deadline}, STOPS[1]]
    assert run(stops=stops)["delay_risk"] == "at_risk"


def test_no_remaining_stops():
    res = run(stops=[])
    assert res["updated_eta_min"] == 0 and res["remaining_geometry"] is None


def test_ingest_and_status_return_remaining_route():
    from logistics.features.tracking.trip_state_service import trip_state_service

    trip_id = "TRIP_TEST_ML"
    trip_state_service.create_trip(
        trip_id,
        "TRUCK_09",
        {"lat": 10.7691, "lng": 106.7064},
        STOPS,
    )
    try:
        with patch.object(rt, "get_route_with_error_handling", return_value=fake_osrm(first_km=2.1, first_min=4.0)):
            r = client.post("/api/v1/gps/ingest", json={
                "trip_id": trip_id, "device_id": "TRUCK_09", "lat": 10.7769, "lng": 106.7009,
                "speed_kmh": 30, "timestamp": "2026-12-01T17:30:00+07:00",
            })
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["source"] == rt.SOURCE_ML
        assert body["remaining_distance_km"] == 2.1
        assert body["eta_to_last_stop_min"] is not None

        status = client.get(f"/api/v1/trips/{trip_id}/status").json()
        assert status["eta_source"] == rt.SOURCE_ML
        assert status["updated_eta_min"] == body["updated_eta_min"]
        assert status["remaining_geometry"]["type"] == "LineString"
        assert status["stops"] and {"lat", "lng", "status"} <= set(status["stops"][0])
    finally:
        trip_state_service.delete_trip(trip_id)


def test_ingest_rejects_bad_timestamp():
    r = client.post("/api/v1/gps/ingest", json={
        "trip_id": "TRIP_BAD_TS", "lat": 10.77, "lng": 106.70, "timestamp": "hôm qua",
    })
    assert r.status_code == 422


def test_last_stop_never_arrives_before_the_next_one():
    res = run(timestamp="2026-12-01T17:00:00+07:00",
              osrm=fake_osrm(first_km=6.72, first_min=15.6, total_km=7.64, total_min=17.15))
    first, last = [e["eta_min"] for e in res["stop_etas"]]
    assert last >= first + 1.5
    assert res["eta_to_last_stop_min"] >= res["updated_eta_min"]


def test_each_gps_point_runs_the_model_once_on_one_thread():
    from eta_model.inference import route_eta_model as rem
    model = rem.load_model()["model"]
    assert model.n_jobs == 1
    with patch.object(model, "predict", wraps=model.predict) as predict:
        run()
    assert predict.call_count == 1
