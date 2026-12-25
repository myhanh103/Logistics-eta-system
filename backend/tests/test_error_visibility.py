import logging
from unittest.mock import MagicMock, patch

import requests

import logistics  # noqa: F401
from logistics.features.tracking import realtime_eta_service as rt
import eta_model.inference.route_eta_model as rem
from logistics.features.routing import candidate_routes as cr
from datetime import datetime

ROUTES = [{"osrm_duration_min": 10.0, "distance_km": 4.0}]
NOW = datetime(2026, 12, 1, 10, 0)


def test_failed_prediction_is_unknown_not_in_domain(caplog):
    bundle = {"model": MagicMock(predict=MagicMock(side_effect=RuntimeError("boom"))), "features": []}
    with patch.object(rem, "load_model", return_value=bundle), caplog.at_level(logging.WARNING, logger=rem.logger.name):
        etas, meta = rem.predict_with_checks(ROUTES, NOW)
    assert etas is None
    assert meta["out_of_domain"] is None
    assert meta["ratio_clamped"] is None
    assert any(r.levelno >= logging.WARNING for r in caplog.records)


def test_realtime_eta_says_domain_unchecked_when_inspection_unknown():
    stops = [{"order_id": "A", "lat": 10.7843, "lng": 106.7064, "status": "PENDING"}]
    osrm = {"success": True, "routes": [{
        "distance": 4500.0, "duration": 540.0, "legs": [{"distance": 4500.0, "duration": 540.0}],
        "geometry": {"type": "LineString", "coordinates": [[106.70, 10.77], [106.71, 10.78]]},
    }]}
    unknown = {"ratio_clamped": None, "out_of_domain": None, "is_peak": False}
    with patch.object(rt, "get_route_with_error_handling", return_value=osrm), patch.object(
        rt, "predict_with_checks", return_value=([12.0, 12.0], unknown)
    ):
        res = rt.calculate_realtime_eta_and_risk(
            10.7769, 106.7009, stops, speed_kmh=30.0, timestamp="2026-12-01T10:30:00+07:00"
        )
    exp = res["eta_explanation"]
    assert exp["source"] == "ml"
    assert exp["confidence"] == "medium"
    assert exp["ratio_clamped"] is None
    assert any("không kiểm tra được" in f.lower() for f in exp["factors"])


def test_osrm_failure_in_candidate_routes_is_logged(caplog):
    with patch.object(cr, "osrm_get", side_effect=requests.ConnectionError("down")), caplog.at_level(
        logging.WARNING, logger=cr.logger.name
    ):
        assert cr._osrm_route([(106.7, 10.77), (106.72, 10.79)]) == []
    assert any("OSRM" in r.getMessage() for r in caplog.records)
