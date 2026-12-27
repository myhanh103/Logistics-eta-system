"""
POST /api/v1/routes/compare: tuyến thật từ OSRM + ETA dự báo bằng model ML.

OSRM được thay bằng dữ liệu giả để test chạy không cần mạng; model ML là file
thật eta_model/models/route_eta_model.joblib.
"""

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import app.api.v1.real_routes as real_routes
from app.main import app
from eta_model.inference import route_eta_model

client = TestClient(app)
URL = "/api/v1/routes/compare"

FAKE_ROUTES = [
    # Tuyến dài hơn nhưng chạy đường lớn (OSRM nhanh)
    {"route_id": "R01", "distance_km": 6.4, "osrm_duration_min": 10.5,
     "geometry": {"type": "LineString", "coordinates": [[106.70, 10.77], [106.72, 10.79]]}},
    # Tuyến ngắn hơn nhưng đường nội đô (OSRM chậm)
    {"route_id": "R02", "distance_km": 5.1, "osrm_duration_min": 12.0,
     "geometry": {"type": "LineString", "coordinates": [[106.70, 10.77], [106.71, 10.79]]}},
]


def _payload(departure="2026-12-01T17:30:00"):
    return {
        "origin": {"lat": 10.7691, "lng": 106.7064},
        "destination": {"lat": 10.7975, "lng": 106.7215},
        "departure_time": departure,
    }


def _compare(departure="2026-12-01T17:30:00"):
    routes = [dict(route) for route in FAKE_ROUTES]
    with patch.object(real_routes, "get_candidate_routes", return_value=routes):
        response = client.post(URL, json=_payload(departure))
    assert response.status_code == 200, response.text
    return response.json()


def _eta(data, route_id):
    return next(r["predicted_duration_min"] for r in data["candidate_routes"] if r["route_id"] == route_id)


def test_model_file_exists():
    assert route_eta_model.MODEL_PATH.exists(), "Chạy ml/training/train_route_eta_model.py để tạo model"


def test_compare_uses_ml_prediction():
    data = _compare()
    assert data["prediction_source"] == "ml_random_forest"
    assert data["model"]["version"]
    for route in data["candidate_routes"]:
        assert route["prediction_source"] == "ml_random_forest"
        assert route["predicted_duration_min"] > 0
        # ETA ML khác thời gian OSRM (đã nhân hệ số kẹt xe)
        assert route["predicted_duration_min"] != route["osrm_duration_min"]
        assert "geometry" in route  # frontend vẫn vẽ được bản đồ


def test_recommended_route_has_lowest_ml_eta():
    data = _compare()
    best = min(data["candidate_routes"], key=lambda r: r["predicted_duration_min"])
    assert data["recommended_route_id"] == best["route_id"]
    assert data["ranking"][0]["route_id"] == best["route_id"]
    assert data["ranking"][0]["predicted_eta_minutes"] == pytest.approx(best["predicted_duration_min"], abs=0.01)


def test_routes_get_different_etas():
    """Model không còn cho mọi tuyến cùng một ETA (lỗi của model cũ theo route_id)."""
    data = _compare()
    assert _eta(data, "R01") != _eta(data, "R02")


def test_eta_depends_on_departure_time():
    rush = _compare("2026-12-01T17:30:00")
    night = _compare("2026-12-01T03:00:00")
    assert _eta(rush, "R01") > _eta(night, "R01")


def test_utc_departure_is_converted_to_vietnam_time():
    # Frontend gửi new Date(...).toISOString() -> giờ UTC có hậu tố Z
    utc = _compare("2026-12-01T10:30:00Z")      # = 17:30 giờ Việt Nam
    local = _compare("2026-12-01T17:30:00")
    assert _eta(utc, "R01") == _eta(local, "R01")


def test_falls_back_to_osrm_when_model_unavailable():
    routes = [dict(route) for route in FAKE_ROUTES]
    with patch.object(real_routes, "get_candidate_routes", return_value=routes), \
         patch.object(real_routes, "predict_route_etas", return_value=None):
        data = client.post(URL, json=_payload()).json()
    assert data["prediction_source"] == "osrm_fallback_not_ml"
    assert data["model"] is None
    assert data["recommended_route_id"] == "R01"  # OSRM nhanh hơn
    for route in data["candidate_routes"]:
        assert route["predicted_duration_min"] == route["osrm_duration_min"]


def test_predict_returns_none_for_missing_model(tmp_path: Path):
    from datetime import datetime
    assert route_eta_model.predict_route_etas(FAKE_ROUTES, datetime(2026, 12, 1, 8), tmp_path / "x.joblib") is None


@pytest.mark.parametrize("bad", [
    {"distance_km": 5.0, "osrm_duration_min": 0},
    {"distance_km": -1, "osrm_duration_min": 10},
    {"distance_km": 5.0},
])
def test_predict_returns_none_for_invalid_route(bad):
    from datetime import datetime
    assert route_eta_model.predict_route_etas([bad], datetime(2026, 12, 1, 8)) is None
