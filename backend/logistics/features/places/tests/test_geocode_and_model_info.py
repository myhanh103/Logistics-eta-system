import json
from unittest.mock import MagicMock, patch

import pytest
import requests
from fastapi.testclient import TestClient

from logistics.features.places import geocode_api as geocode
from logistics.features.analytics import model_info_api as model_info
from logistics.application import create_app
app = create_app()

client = TestClient(app)

NOMINATIM_SEARCH = [
    {
        "name": "Chợ Bến Thành",
        "display_name": "Chợ Bến Thành, Lê Lợi, Phường Bến Thành, Quận 1, Thành phố Hồ Chí Minh",
        "lat": "10.7725",
        "lon": "106.6980",
        "address": {"suburb": "Phường Bến Thành"},
    }
]


@pytest.fixture(autouse=True)
def _no_wait_and_clean_cache(monkeypatch):
    monkeypatch.setattr(geocode, "MIN_INTERVAL_S", 0)
    geocode._cache.clear()
    yield
    geocode._cache.clear()


def _fake_response(payload):
    response = MagicMock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


def test_search_returns_places_in_hcmc():
    with patch.object(geocode.requests, "get", return_value=_fake_response(NOMINATIM_SEARCH)) as get:
        r = client.get("/api/v1/geocode/search", params={"q": "Chợ Bến Thành"})
    assert r.status_code == 200
    place = r.json()["results"][0]
    assert place["name"] == "Chợ Bến Thành, Phường Bến Thành"
    assert place["lat"] == pytest.approx(10.7725) and place["lng"] == pytest.approx(106.698)

    params = get.call_args.kwargs["params"]
    assert params["bounded"] == 1 and params["countrycodes"] == "vn"
    assert "LogisticsETA" in get.call_args.kwargs["headers"]["User-Agent"]


def test_search_is_cached():
    with patch.object(geocode.requests, "get", return_value=_fake_response(NOMINATIM_SEARCH)) as get:
        client.get("/api/v1/geocode/search", params={"q": "Chợ Bến Thành"})
        client.get("/api/v1/geocode/search", params={"q": "Chợ Bến Thành"})
    assert get.call_count == 1


def test_search_rejects_short_query():
    assert client.get("/api/v1/geocode/search", params={"q": "ab"}).status_code == 422


def test_search_upstream_error_returns_502():
    with patch.object(geocode.requests, "get", side_effect=requests.ConnectionError("offline")):
        r = client.get("/api/v1/geocode/search", params={"q": "Landmark 81"})
    assert r.status_code == 502


def test_reverse_returns_name():
    payload = {"name": "Landmark 81", "display_name": "Landmark 81, Bình Thạnh", "address": {"suburb": "Phường 22"}}
    with patch.object(geocode.requests, "get", return_value=_fake_response(payload)):
        r = client.get("/api/v1/geocode/reverse", params={"lat": 10.7948, "lng": 106.7219})
    assert r.status_code == 200
    assert r.json()["name"] == "Landmark 81, Phường 22"


def test_reverse_falls_back_to_coordinates():
    with patch.object(geocode.requests, "get", return_value=_fake_response({"error": "Unable to geocode"})):
        r = client.get("/api/v1/geocode/reverse", params={"lat": 10.5, "lng": 106.5})
    assert r.json()["name"] == "10.50000, 106.50000"


def test_model_metrics_from_real_report():
    r = client.get("/api/v1/model/metrics")
    assert r.status_code == 200
    data = r.json()
    assert data["model_loaded"] is True
    overall = data["metrics"]["time_split"]["overall"]
    for key in ("baseline_route_mean", "rf_old_route_id", "rf_new_ratio"):
        assert "mae_min" in overall[key]


def test_model_metrics_missing_report(tmp_path, monkeypatch):
    monkeypatch.setattr(model_info, "METRICS_PATH", tmp_path / "missing.json")
    assert client.get("/api/v1/model/metrics").status_code == 404


def test_model_metrics_includes_latest_benchmark(tmp_path, monkeypatch):
    (tmp_path / "benchmark_20261201_080000.json").write_text(json.dumps({"results": {"x": {"p95_ms": 1}}}))
    monkeypatch.setattr(model_info, "BENCHMARK_DIR", tmp_path)
    assert client.get("/api/v1/model/metrics").json()["latest_benchmark"]["results"]["x"]["p95_ms"] == 1


def test_cache_hit_not_blocked_by_slow_nominatim_call():
    import threading
    import time

    with patch.object(geocode.requests, "get", return_value=_fake_response(NOMINATIM_SEARCH)):
        client.get("/api/v1/geocode/search", params={"q": "Chợ Bến Thành"})
    started = threading.Event()

    def slow_get(*args, **kwargs):
        started.set()
        time.sleep(1.0)
        return _fake_response(NOMINATIM_SEARCH)
    with patch.object(geocode.requests, "get", side_effect=slow_get):
        t = threading.Thread(target=lambda: client.get("/api/v1/geocode/search", params={"q": "Landmark 81"}))
        t.start()
        assert started.wait(5)
        t0 = time.monotonic()
        r = client.get("/api/v1/geocode/search", params={"q": "Chợ Bến Thành"})
        elapsed = time.monotonic() - t0
        t.join()
    assert r.status_code == 200 and elapsed < 0.5


def test_nominatim_calls_stay_one_per_second(monkeypatch):
    monkeypatch.setattr(geocode, "MIN_INTERVAL_S", 1.0)
    monkeypatch.setattr(geocode, "_next_call", 0.0)
    sleeps = []
    clock = [5000.0]
    monkeypatch.setattr(geocode.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(geocode.time, "sleep", sleeps.append)
    with patch.object(geocode.requests, "get", return_value=_fake_response(NOMINATIM_SEARCH)):
        for q in ("Địa điểm một", "Địa điểm hai", "Địa điểm ba"):
            assert client.get("/api/v1/geocode/search", params={"q": q}).status_code == 200
    assert sleeps == [pytest.approx(1.0), pytest.approx(2.0)]
