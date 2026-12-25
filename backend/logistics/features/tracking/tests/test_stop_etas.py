import pytest

from logistics.features.tracking.realtime_eta_service import calculate_realtime_eta_and_risk

NOW = "2026-11-10T08:00:00+07:00"
STOPS = [
    {"order_id": "A", "lat": 10.7800, "lng": 106.7000, "service_s": 300.0, "deadline": "2026-11-10T09:00:00+07:00"},
    {"order_id": "B", "lat": 10.7900, "lng": 106.7000, "service_s": 300.0, "deadline": "2026-11-10T08:05:00+07:00"},
    {"order_id": "C", "lat": 10.8000, "lng": 106.7000, "service_s": 300.0},
]


def test_stop_etas_match_next_and_last_and_grow_along_the_route(monkeypatch):
    monkeypatch.setenv("ETA_SERVICE_TIME", "1")
    res = calculate_realtime_eta_and_risk(10.7700, 106.7000, STOPS, 3.0, NOW)
    etas = res["stop_etas"]
    assert [e["order_id"] for e in etas] == ["A", "B", "C"]
    assert etas[0]["eta_min"] == res["updated_eta_min"] and etas[-1]["eta_min"] == res["eta_to_last_stop_min"]
    assert etas[0]["eta_min"] < etas[1]["eta_min"] < etas[2]["eta_min"]
    assert etas[0]["distance_km"] == res["remaining_distance_km"]
    assert etas[-1]["distance_km"] == res["remaining_total_distance_km"]
    assert etas[0]["delay_risk"] == res["delay_risk"] == "on_time"
    assert etas[1]["delay_risk"] == "late"


def test_no_stop_etas_when_trip_done():
    assert calculate_realtime_eta_and_risk(10.77, 106.70, [], None, NOW)["stop_etas"] == []


from unittest.mock import patch  # noqa: E402

from logistics.features.tracking import realtime_eta_service as rt  # noqa: F401

THREE = [dict(s, deadline=None) for s in STOPS]


def _osrm(legs):
    return {"success": True, "routes": [{
        "distance": sum(km for km, _ in legs) * 1000, "duration": sum(m for _, m in legs) * 60,
        "legs": [{"distance": km * 1000, "duration": m * 60} for km, m in legs],
        "geometry": {"type": "LineString", "coordinates": [[106.70, 10.77], [106.70, 10.80]]}}]}


def _run(osrm):
    with patch.object(rt, "get_route_with_error_handling", return_value=osrm):
        return rt.calculate_realtime_eta_and_risk(10.7700, 106.7000, THREE, 30.0, "2026-12-01T10:00:00+07:00")


@pytest.mark.parametrize("osrm", [
    _osrm([(1.0, 3.0), (1.5, 4.0), (2.0, 5.0)]),
    {**_osrm([(1.0, 3.0)]), "routes": [{**_osrm([(4.5, 12.0)])["routes"][0], "legs": []}]},
])
def test_stop_etas_on_osrm_ml_branch(osrm, monkeypatch):
    monkeypatch.setenv("ETA_SERVICE_TIME", "1")
    res = _run(osrm)
    assert res["source"] in (rt.SOURCE_ML, rt.SOURCE_OSRM)
    etas = res["stop_etas"]
    assert etas[0]["eta_min"] == res["updated_eta_min"] and etas[-1]["eta_min"] == res["eta_to_last_stop_min"]
    assert etas[0]["eta_min"] < etas[1]["eta_min"] < etas[2]["eta_min"]
    assert etas[0]["distance_km"] == res["remaining_distance_km"]
    assert etas[-1]["distance_km"] == pytest.approx(res["remaining_total_distance_km"], abs=0.01)


def test_first_stop_distance_matches_when_vehicle_is_at_the_stop(monkeypatch):
    res = _run(_osrm([(0.0, 0.0), (1.5, 4.0), (2.0, 5.0)]))
    assert res["stop_etas"][0]["distance_km"] == res["remaining_distance_km"]
