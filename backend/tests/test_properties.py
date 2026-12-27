"""
Property-based tests (Hypothesis), readiness endpoint tests (/health/ready),
and targeted error/edge-path coverage for endpoints.py & osrm_adapter.py.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

import app.api.v1.endpoints as endpoints
import app.services.osrm_adapter as osrm_adapter
from app.main import app
import route_selector as src_rs

client = TestClient(app)


# =====================================================================
# C3: Property-based tests với Hypothesis
# =====================================================================

@given(
    etas=st.lists(
        st.floats(min_value=0.01, max_value=1e5, allow_nan=False, allow_infinity=False),
        min_size=1,
        max_size=10,
    )
)
@settings(max_examples=50)
def test_prop_route_selector_always_picks_minimum_eta(etas):
    cands = [
        src_rs.RouteCandidate(route_id=f"R_{i}", eta_ml=eta, distance_m=1000.0 + i)
        for i, eta in enumerate(etas)
    ]
    res = src_rs.select_route(cands)
    min_eta = min(etas)
    assert res.best.eta_s <= min_eta + 1e-6


@given(
    bad_lat=st.one_of(
        st.floats(max_value=-90.0001, allow_nan=False, allow_infinity=False),
        st.floats(min_value=90.0001, allow_nan=False, allow_infinity=False),
    )
)
@settings(max_examples=30)
def test_prop_gps_ingest_rejects_out_of_range_lat(bad_lat):
    res = client.post("/api/v1/gps/ingest", json={
        "trip_id": "TRIP_101",
        "lat": bad_lat,
        "lng": 106.70,
        "timestamp": "2026-11-10T14:35:00Z",
    })
    assert res.status_code == 422


@given(extra_minutes=st.integers(min_value=6, max_value=100000))
@settings(max_examples=30)
def test_prop_gps_ingest_rejects_future_timestamp_over_5min(extra_minutes):
    future_ts = (datetime.now(timezone.utc) + timedelta(minutes=extra_minutes)).isoformat()
    res = client.post("/api/v1/gps/ingest", json={
        "trip_id": "TRIP_101",
        "lat": 10.77,
        "lng": 106.70,
        "timestamp": future_ts,
    })
    assert res.status_code == 422


# =====================================================================
# C2: GET /api/v1/health/ready
# =====================================================================

def test_health_ready_200_when_osrm_and_model_ok():
    ok_resp = MagicMock(status_code=200)
    with patch.object(endpoints, "load_route_eta_model", return_value={"model": "ok"}), \
         patch.object(endpoints.requests, "get", return_value=ok_resp):
        res = client.get("/api/v1/health/ready")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ready"
    assert body["model_loaded"] is True
    assert body["osrm_reachable"] is True
    assert isinstance(body["active_trips"], int)
    assert isinstance(body["osrm_cache_size"], int)


def test_health_ready_503_when_osrm_down():
    with patch.object(endpoints, "load_route_eta_model", return_value={"model": "ok"}), \
         patch.object(endpoints.requests, "get", side_effect=requests.ConnectionError("down")):
        res = client.get("/api/v1/health/ready")
    assert res.status_code == 503
    body = res.json()
    assert body["status"] == "degraded"
    assert body["osrm_reachable"] is False


# =====================================================================
# C4: Nâng độ phủ endpoints.py và osrm_adapter.py
# =====================================================================

def test_osrm_adapter_get_candidate_routes():
    fake = [{"route_id": "R01", "distance_km": 5.0, "osrm_duration_min": 10.0}]
    with patch.object(osrm_adapter, "build_candidate_routes", return_value=fake) as m:
        res = osrm_adapter.get_candidate_routes({"lat": 10.77, "lng": 106.69}, {"lat": 10.79, "lng": 106.72})
    assert res == fake
    m.assert_called_once()


def test_endpoints_edge_and_error_branches(tmp_path):
    # routes/predict, routes/compare-ml, routes/update-eta đã gỡ (audit 12/2026) nên các nhánh
    # edge-case/500 của chúng gỡ theo; chỉ còn nhánh gps/ingest + multistop dưới đây.

    # gps/ingest empty trip_id -> 400
    assert client.post("/api/v1/gps/ingest", json={
        "trip_id": "   ", "lat": 10.77, "lng": 106.70, "timestamp": "2026-11-10T10:00:00Z"
    }).status_code == 400

    # multistop OSRM success branch + geometry
    fake_plan = SimpleNamespace(
        sequence=["ORD_1"],
        stops=[SimpleNamespace(seq=1, order_id="ORD_1", arrival_s=120.0, complete_s=180.0, late=False)],
        total_time_s=180.0,
        total_distance_m=1500.0,
    )
    fake_opt = SimpleNamespace(optimal=fake_plan, evaluated=1)
    ms_payload = {
        "depot": {"lat": 10.7691, "lng": 106.7064},
        "delivery_points": [{"order_id": "ORD_1", "lat": 10.7760, "lng": 106.7062}],
        "return_to_depot": True,
    }
    with patch.object(endpoints, "optimize_with_osrm", return_value=fake_opt), \
         patch.object(endpoints, "planned_route", return_value={"source": "OSRM", "geometry": {"type": "LineString", "coordinates": [[106.7, 10.7], [106.71, 10.78]]}}):
        res_ms = client.post("/api/v1/routes/multistop", json=ms_payload)
        assert res_ms.status_code == 200
        assert res_ms.json()["source"] == "OSRM_OPTIMIZED"
        assert res_ms.json()["geometry"]["type"] == "LineString"

    # multistop OptimizerInputError -> 422 and unexpected Exception -> 500
    with patch.object(endpoints, "optimize_with_osrm", side_effect=endpoints.OptimizerInputError("bad input")):
        assert client.post("/api/v1/routes/multistop", json=ms_payload).status_code == 422
    with patch.object(endpoints, "optimize_with_osrm", side_effect=RuntimeError("unexpected")):
        assert client.post("/api/v1/routes/multistop", json=ms_payload).status_code == 500

    # traffic/summary filters, empty result, missing file (404), and read error (500)
    assert client.get("/api/v1/traffic/summary?segment_id=SEG01").status_code == 200
    res_empty = client.get("/api/v1/traffic/summary?segment_id=NO_SUCH_SEG")
    assert res_empty.status_code == 200 and res_empty.json()["total_records"] == 0

    with patch.object(endpoints, "DATA_DIR", tmp_path):
        assert client.get("/api/v1/traffic/summary").status_code == 404
        (tmp_path / "traffic_observations.csv").write_text("bad_col\n1\n", encoding="utf-8")
        assert client.get("/api/v1/traffic/summary").status_code == 500
