"""
Độ ổn định: khóa theo chuyến cho /gps/ingest, lỗi chưa xử lý không lộ chi tiết, cache OSRM.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import pytest
import requests
from fastapi.testclient import TestClient

import app.api.v1.endpoints as endpoints
import app.api.v1.trips as trips_api
from app.main import app
from app.services.trip_state_service import trip_state_service
from osm.routing import osrm_cache

client = TestClient(app)


# ---------------------------------------------------------------------------
# Khóa theo chuyến
# ---------------------------------------------------------------------------
def _slow_eta(current_lat, current_lng, remaining_stops, speed_kmh, timestamp):
    """ETA giả = vĩ độ hiện tại. GPS càng sớm càng chậm, nên nếu không có khóa thì GPS cũ
    sẽ ghi ETA sau cùng, đè lên kết quả của GPS mới."""
    time.sleep(max(0.0, (10.712 - current_lat)) * 10)
    return {
        "updated_eta_min": current_lat, "remaining_distance_km": 1.0, "delay_risk": "on_time",
        "source": "TEST", "remaining_total_distance_km": 1.0, "eta_to_last_stop_min": current_lat,
        "remaining_geometry": None, "traffic_delay_warning": False, "warning_message": "",
    }


def test_concurrent_gps_for_one_trip_keeps_state_consistent():
    trip_id = "TRIP_LOCK_TEST"
    trip_state_service.delete_trip(trip_id)
    trip_state_service.create_trip(
        trip_id,
        "TRUCK_LOCK",
        {"lat": 10.70, "lng": 106.70},
        [{"order_id": "S1", "lat": 10.80, "lng": 106.80}],
    )
    results = []

    def send(i):
        res = client.post("/api/v1/gps/ingest", json={
            "trip_id": trip_id, "lat": 10.70 + i / 1000, "lng": 106.70, "speed_kmh": 20,
            "timestamp": f"2026-12-08T10:00:{i:02d}+07:00"})
        results.append(res.status_code)

    with patch.object(endpoints, "calculate_realtime_eta_and_risk", side_effect=_slow_eta):
        threads = [threading.Thread(target=send, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    assert set(results) <= {200, 422}          # 422 = GPS cũ hơn GPS đã nhận, đúng thiết kế
    trip = trip_state_service.get_trip(trip_id)
    # ETA đã lưu phải khớp với vị trí đã lưu (cùng một lần xử lý), không lẫn của request khác
    assert trip["current_eta_min"] == trip["last_location"]["lat"]
    trip_state_service.delete_trip(trip_id)


def test_trip_lock_is_per_trip():
    a1 = trip_state_service.trip_lock("A")
    assert trip_state_service.trip_lock("A") is a1
    assert trip_state_service.trip_lock("B") is not a1


# ---------------------------------------------------------------------------
# Lỗi chưa xử lý
# ---------------------------------------------------------------------------
def test_unhandled_error_returns_generic_message():
    safe_client = TestClient(app, raise_server_exceptions=False)
    with patch.object(trips_api, "planned_route", side_effect=RuntimeError("mat khau bi lo")):
        res = safe_client.post("/api/v1/trips", json={
            "trip_id": "TRIP_ERR", "depot": {"lat": 10.77, "lng": 106.70},
            "stops": [{"order_id": "A", "lat": 10.78, "lng": 106.70}]})
    assert res.status_code == 500
    assert "mat khau" not in res.text
    assert "Lỗi hệ thống" in res.json()["detail"]


# ---------------------------------------------------------------------------
# Cache OSRM
# ---------------------------------------------------------------------------
class FakeOsrm(BaseHTTPRequestHandler):
    calls = 0
    status = 200

    def log_message(self, *args):
        pass

    def do_GET(self):
        FakeOsrm.calls += 1
        body = json.dumps({"code": "Ok" if FakeOsrm.status == 200 else "Error",
                           "routes": [{"distance": 1000, "duration": 120}]}).encode()
        self.send_response(FakeOsrm.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def osrm(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOsrm)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    FakeOsrm.calls, FakeOsrm.status = 0, 200
    monkeypatch.setenv("OSRM_CACHE_TTL_S", "600")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    osrm_cache.clear()
    yield f"http://127.0.0.1:{server.server_port}/route/v1/driving"
    server.shutdown()
    osrm_cache.clear()


def test_cache_hits_for_nearby_coordinates(osrm):
    params = {"overview": "full"}
    s1, d1 = osrm_cache.osrm_get(f"{osrm}/106.700001,10.770001;106.710001,10.780001", params)
    s2, d2 = osrm_cache.osrm_get(f"{osrm}/106.700004,10.770003;106.710002,10.780004", params)  # lệch < 1 m
    assert s1 == s2 == 200 and d1 == d2
    assert FakeOsrm.calls == 1
    assert osrm_cache.stats()["hits"] == 1
    osrm_cache.osrm_get(f"{osrm}/106.700001,10.770001;106.710001,10.780001", {"overview": "false"})
    assert FakeOsrm.calls == 2                                   # tham số khác -> gọi lại


def test_cache_returns_copies(osrm):
    url = f"{osrm}/106.70,10.77;106.71,10.78"
    _, data = osrm_cache.osrm_get(url)
    data["routes"].clear()                                       # nơi gọi sửa kết quả
    _, again = osrm_cache.osrm_get(url)
    assert again["routes"] and FakeOsrm.calls == 1


def test_cache_skips_errors_and_can_be_disabled(osrm, monkeypatch):
    url = f"{osrm}/106.70,10.77;106.71,10.78"
    FakeOsrm.status = 500
    assert osrm_cache.osrm_get(url)[0] == 500
    FakeOsrm.status = 200
    assert osrm_cache.osrm_get(url)[0] == 200                    # lỗi không bị lưu
    assert FakeOsrm.calls == 2
    monkeypatch.setenv("OSRM_CACHE_TTL_S", "0")
    osrm_cache.osrm_get(url)
    assert FakeOsrm.calls == 3                                   # TTL 0 = tắt cache


def test_cache_size_limit(osrm, monkeypatch):
    monkeypatch.setenv("OSRM_CACHE_SIZE", "2")
    for i in range(4):
        osrm_cache.osrm_get(f"{osrm}/106.7{i},10.77;106.71,10.78")
    assert osrm_cache.stats()["size"] == 2


def test_network_error_still_raises(monkeypatch):
    monkeypatch.setenv("OSRM_CACHE_TTL_S", "600")
    osrm_cache.clear()
    with pytest.raises(requests.RequestException):
        osrm_cache.osrm_get("http://127.0.0.1:9/route/v1/driving/106.7,10.7;106.8,10.8", timeout=1)
    assert osrm_cache.stats()["size"] == 0


def test_cache_ttl_expiry_refetches_osrm(osrm, monkeypatch):
    monkeypatch.setenv("OSRM_CACHE_TTL_S", "0.05")
    url = f"{osrm}/106.70,10.77;106.71,10.78"
    assert osrm_cache.osrm_get(url)[0] == 200
    assert osrm_cache.osrm_get(url)[0] == 200
    assert FakeOsrm.calls == 1
    time.sleep(0.08)
    assert osrm_cache.osrm_get(url)[0] == 200
    assert FakeOsrm.calls == 2
