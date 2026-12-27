"""
Regression tests for BUG-01 through BUG-20.
Each test initially marked xfail(strict=True) until its group is fixed.
"""

from unittest.mock import MagicMock

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.route_selector import (
    RouteCandidate,
    fill_osrm_fallback,
    resolve_eta,
    select_route,
    select_route_with_fallback,
)
from app.services.trip_state_service import TripStateStore

client = TestClient(app)


# =====================================================================
# NHÓM 4: Route Selector (BUG-01 .. BUG-07, cả hai bản)
# =====================================================================

def test_bug_01_fill_osrm_fallback_cache_float_return():
    osrm = MagicMock()
    osrm.route.return_value = 123.0
    c1 = RouteCandidate(route_id="R1", origin=(10.0, 106.0), destination=(10.1, 106.1))
    c2 = RouteCandidate(route_id="R2", origin=(10.0, 106.0), destination=(10.1, 106.1))
    filled, failures = fill_osrm_fallback([c1, c2], osrm)
    assert not failures
    assert filled[0].eta_osrm == 123.0
    assert filled[1].eta_osrm == 123.0


def test_bug_02_fill_osrm_fallback_list_coords_cache():
    osrm = MagicMock()
    osrm.route.return_value = MagicMock(duration_s=100.0, distance_m=1000.0)
    c1 = RouteCandidate(route_id="R1", origin=[10.0, 106.0], destination=[10.1, 106.1])
    c2 = RouteCandidate(route_id="R2", origin=[10.0, 106.0], destination=[10.1, 106.1])
    filled, failures = fill_osrm_fallback([c1, c2], osrm)
    assert not failures
    assert filled[1].eta_osrm == 100.0


def test_bug_03_from_dict_strict_drivable():
    c = RouteCandidate.from_dict({"route_id": "R1", "drivable": "false", "eta_ml": 100.0})
    assert c.drivable is False
    assert RouteCandidate.from_dict({"route_id": "R1b", "drivable": 0, "eta_ml": 100.0}).drivable is False
    assert RouteCandidate.from_dict({"route_id": "R1c", "drivable": "true", "eta_ml": 100.0}).drivable is True
    with pytest.raises(ValueError):
        RouteCandidate.from_dict({"route_id": "R2", "drivable": "maybe", "eta_ml": 100.0})


def test_bug_04_resolve_eta_numpy_types():
    c1 = RouteCandidate(route_id="R1", eta_ml=np.float32(120.0))
    c2 = RouteCandidate(route_id="R2", eta_ml=np.int64(90))
    eta1, src1 = resolve_eta(c1)
    eta2, src2 = resolve_eta(c2)
    assert eta1 == pytest.approx(120.0) and src1 is not None
    assert eta2 == pytest.approx(90.0) and src2 is not None


def test_bug_05_no_duplicate_excluded_or_warnings():
    osrm = MagicMock()
    osrm.route.side_effect = RuntimeError("timeout")
    c_ok = RouteCandidate(route_id="R_OK", eta_ml=100.0)
    c_fail1 = RouteCandidate(route_id="R_F1", origin=(10.0, 106.0), destination=(10.1, 106.1))
    c_fail2 = RouteCandidate(route_id="R_F2", origin=(10.2, 106.2), destination=(10.3, 106.3))
    res = select_route_with_fallback([c_ok, c_fail1, c_fail2], osrm)
    excluded_ids = [rid for rid, _ in res.excluded]
    assert len(excluded_ids) == len(set(excluded_ids))
    assert len(res.warnings) == len(set(res.warnings))


def test_bug_06_duplicate_id_after_filtering_non_drivable():
    c_bad = RouteCandidate(route_id="R1", drivable=False, eta_ml=50.0)
    c_good = RouteCandidate(route_id="R1", drivable=True, eta_ml=100.0)
    res = select_route([c_bad, c_good])
    assert res.best.route_id == "R1"


def test_bug_07_from_dict_rejects_empty_or_none_route_id():
    for bad in (None, "", "   "):
        with pytest.raises(ValueError):
            RouteCandidate.from_dict({"route_id": bad, "eta_ml": 100.0})


def test_group4_select_route_with_fallback_does_not_mutate_input():
    osrm = MagicMock()
    osrm.route.return_value = MagicMock(duration_s=150.0, distance_m=2000.0)
    c1 = RouteCandidate(route_id="R1", origin=(10.0, 106.0), destination=(10.1, 106.1))
    res = select_route_with_fallback([c1], osrm)
    assert res.best.route_id == "R1"
    assert c1.eta_osrm is None
    assert c1.distance_m is None


def test_group4_src_route_selector_parity():
    import route_selector as src_rs
    from osrm_client import OsrmError

    # BUG-01 & BUG-02 on src/route_selector
    osrm = MagicMock()
    osrm.route.return_value = 111.0
    c1 = src_rs.RouteCandidate(route_id="R1", origin=[10.0, 106.0], destination=[10.1, 106.1])
    c2 = src_rs.RouteCandidate(route_id="R2", origin=[10.0, 106.0], destination=[10.1, 106.1])
    filled, failures = src_rs.fill_osrm_fallback([c1, c2], osrm)
    assert not failures
    assert filled[0].eta_osrm == 111.0 and filled[1].eta_osrm == 111.0
    assert osrm.route.call_count == 1

    # BUG-03 & BUG-07 on src/route_selector
    assert src_rs.RouteCandidate.from_dict({"route_id": "R1", "drivable": "false"}).drivable is False
    with pytest.raises(ValueError):
        src_rs.RouteCandidate.from_dict({"route_id": "R1", "drivable": "invalid"})
    for bad in (None, "", "   "):
        with pytest.raises(ValueError):
            src_rs.RouteCandidate.from_dict({"route_id": bad})

    # BUG-04 on src/route_selector
    eta_np, src_np = src_rs.resolve_eta(src_rs.RouteCandidate(route_id="R_NP", eta_ml=np.float32(80.0)))
    assert eta_np == pytest.approx(80.0) and src_np == src_rs.SOURCE_ML

    # BUG-05 & BUG-06 on src/route_selector
    osrm_err = MagicMock()
    osrm_err.route.side_effect = OsrmError("down")
    r_bad = src_rs.RouteCandidate(route_id="R1", drivable=False, eta_ml=10.0)
    r_good = src_rs.RouteCandidate(route_id="R1", drivable=True, eta_ml=50.0)
    r_fail = src_rs.RouteCandidate(route_id="R_F", origin=(10.0, 106.0), destination=(10.1, 106.1))
    res = src_rs.select_route_with_fallback([r_bad, r_good, r_fail], osrm_err)
    assert res.best.route_id == "R1"
    excluded_ids = [rid for rid, _ in res.excluded]
    assert len(excluded_ids) == len(set(excluded_ids))


# =====================================================================
# NHÓM 3: Input Validation (BUG-08 .. BUG-13, BUG-19, BUG-20)
# =====================================================================

def test_bug_08_multistop_max_stops():
    payload = {
        "depot": {"lat": 10.7691, "lng": 106.7064},
        "delivery_points": [
            {"order_id": f"ORD_{i}", "lat": 10.77 + i * 0.005, "lng": 106.70}
            for i in range(6)
        ],
    }
    res = client.post("/api/v1/routes/multistop", json=payload)
    assert res.status_code == 422


def test_bug_09_multistop_invalid_order_id_and_negative_times():
    base_depot = {"lat": 10.7691, "lng": 106.7064}
    dup_payload = {
        "depot": base_depot,
        "delivery_points": [
            {"order_id": "ORD_1", "lat": 10.776, "lng": 106.706},
            {"order_id": "ORD_1", "lat": 10.784, "lng": 106.706},
        ],
    }
    assert client.post("/api/v1/routes/multistop", json=dup_payload).status_code == 422

    empty_id = {
        "depot": base_depot,
        "delivery_points": [{"order_id": "  ", "lat": 10.776, "lng": 106.706}],
    }
    assert client.post("/api/v1/routes/multistop", json=empty_id).status_code == 422

    neg_svc = {
        "depot": base_depot,
        "delivery_points": [{"order_id": "ORD_1", "lat": 10.776, "lng": 106.706, "service_s": -10}],
    }
    assert client.post("/api/v1/routes/multistop", json=neg_svc).status_code == 422

    neg_dl = {
        "depot": base_depot,
        "delivery_points": [{"order_id": "ORD_1", "lat": 10.776, "lng": 106.706, "deadline_s": -1}],
    }
    assert client.post("/api/v1/routes/multistop", json=neg_dl).status_code == 422

    neg_start = {
        "depot": base_depot,
        "delivery_points": [{"order_id": "ORD_1", "lat": 10.776, "lng": 106.706}],
        "start_time_s": -5,
    }
    assert client.post("/api/v1/routes/multistop", json=neg_start).status_code == 422


def test_bug_10_multistop_rejects_nan_service_s():
    raw = '{"depot": {"lat": 10.7691, "lng": 106.7064}, "delivery_points": [{"order_id": "O1", "lat": 10.776, "lng": 106.706, "service_s": NaN}]}'
    res = client.post("/api/v1/routes/multistop", content=raw, headers={"Content-Type": "application/json"})
    assert res.status_code == 422


# test_bug_11/12/13 (routes/predict, routes/compare-ml invalid-input checks) gỡ cùng lúc với 3
# endpoint đã bỏ (audit 12/2026) — xem app/api/v1/endpoints.py.


def test_bug_19_trips_invalid_trip_id_and_empty_vehicle_id():
    base = {
        "depot": {"lat": 10.7691, "lng": 106.7064},
        "stops": [{"order_id": "A1", "lat": 10.776, "lng": 106.706}],
    }
    assert client.post("/api/v1/trips", json={**base, "trip_id": "../bad id!"}).status_code == 422
    assert client.post("/api/v1/trips", json={**base, "trip_id": "A" * 65}).status_code == 422
    assert client.post("/api/v1/trips", json={**base, "trip_id": "TRIP_OK_1", "vehicle_id": "   "}).status_code == 422


def test_bug_20_gps_ingest_rejects_nan():
    raw = '{"trip_id": "TRIP_101", "lat": NaN, "lng": 106.70, "timestamp": "2026-11-10T14:35:00Z"}'
    res = client.post("/api/v1/gps/ingest", content=raw, headers={"Content-Type": "application/json"})
    assert res.status_code == 422


# =====================================================================
# NHÓM 1: Trip State & Timestamps (BUG-14 .. BUG-16, Race)
# =====================================================================

def test_bug_14_naive_and_invalid_timestamp():
    store = TripStateStore(":memory:")
    try:
        store.create_trip("T_TZ", "V1", {"lat": 10.0, "lng": 106.0}, [{"order_id": "S1", "lat": 10.1, "lng": 106.1}])
        store.process_gps_ping("T_TZ", 10.01, 106.01, "2026-11-10T10:00:00Z")
        # 17:05 UTC+7 == 10:05 UTC > 10:00 UTC -> must succeed without TypeError
        res = store.process_gps_ping("T_TZ", 10.02, 106.02, "2026-11-10T17:05:00")
        assert res["trip"]["last_timestamp"] == "2026-11-10T17:05:00"
        with pytest.raises(ValueError):
            store.process_gps_ping("T_TZ", 10.03, 106.03, "not-a-timestamp")
    finally:
        store.close()


def test_bug_15_reject_far_future_timestamp():
    from app.services.trip_state_service import trip_state_service
    trip_state_service.create_trip(
        "TRIP_BUG15",
        "TRUCK_15",
        {"lat": 10.7691, "lng": 106.7064},
        [{"order_id": "S1", "lat": 10.8021, "lng": 106.6438}],
    )
    try:
        res = client.post("/api/v1/gps/ingest", json={
            "trip_id": "TRIP_BUG15",
            "lat": 10.7769,
            "lng": 106.7009,
            "speed_kmh": 30.0,
            "timestamp": "2099-01-01T00:00:00Z",
        })
        assert res.status_code == 422
    finally:
        trip_state_service.delete_trip("TRIP_BUG15")


def test_bug_16_unknown_trip_id_returns_404():
    res = client.post("/api/v1/gps/ingest", json={
        "trip_id": "GHOST_TRIP_999",
        "lat": 10.7769,
        "lng": 106.7009,
        "speed_kmh": 30.0,
        "timestamp": "2026-11-10T14:35:00Z",
    })
    assert res.status_code == 404


def test_group1_concurrent_20_pings_no_lost_updates():
    from concurrent.futures import ThreadPoolExecutor

    store = TripStateStore(":memory:")
    try:
        store.create_trip(
            "T_RACE",
            "V1",
            {"lat": 10.0, "lng": 106.0},
            [{"order_id": "S1", "lat": 10.5, "lng": 106.5}],
        )
        timestamps = [f"2026-11-10T10:{i:02d}:00Z" for i in range(20)]

        def send_ping(idx: int):
            try:
                store.process_gps_ping("T_RACE", 10.0 + idx * 0.001, 106.0 + idx * 0.001, timestamps[idx])
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(send_ping, range(20)))

        assert any(results)
        final_trip = store.get_trip("T_RACE")
        # The final last_timestamp must correspond to the highest accepted timestamp index
        max_accepted_idx = max(i for i, ok in enumerate(results) if ok)
        assert final_trip["last_timestamp"] == timestamps[max_accepted_idx]
        assert final_trip["last_location"]["lat"] == pytest.approx(10.0 + max_accepted_idx * 0.001)
    finally:
        store.close()


# =====================================================================
# NHÓM 5: Traffic Delay Warning (BUG-17)
# =====================================================================

def test_bug_17_omitted_speed_does_not_warn():
    from app.services.trip_state_service import trip_state_service
    trip_state_service.create_trip(
        "TRIP_BUG17",
        "TRUCK_17",
        {"lat": 10.7691, "lng": 106.7064},
        [{"order_id": "S1", "lat": 10.8021, "lng": 106.6438}],
    )
    try:
        res_none = client.post("/api/v1/gps/ingest", json={
            "trip_id": "TRIP_BUG17",
            "lat": 10.7769,
            "lng": 106.7009,
            "timestamp": "2026-11-10T14:40:00Z",
        })
        assert res_none.status_code == 200
        assert res_none.json()["traffic_delay_warning"] is False

        res_zero = client.post("/api/v1/gps/ingest", json={
            "trip_id": "TRIP_BUG17",
            "lat": 10.7769,
            "lng": 106.7009,
            "speed_kmh": 0.0,
            "timestamp": "2026-11-10T14:41:00Z",
        })
        assert res_zero.status_code == 200
        assert res_zero.json()["traffic_delay_warning"] is True
    finally:
        trip_state_service.delete_trip("TRIP_BUG17")


# =====================================================================
# NHÓM 2: Stop Detection (BUG-18)
# =====================================================================

def test_bug_18_sparse_ping_segment_and_order():
    store = TripStateStore(":memory:")
    try:
        # Stops along lat=10.7700, lng=106.7050 and 106.7100; stop 1 is ~500m from start, stop 2 is ~1km
        store.create_trip(
            "T_SEG",
            "V1",
            {"lat": 10.7700, "lng": 106.7000},
            [
                {"order_id": "S1", "lat": 10.77036, "lng": 106.7050},  # ~40m north of road
                {"order_id": "S2", "lat": 10.77036, "lng": 106.7100},
            ],
        )
        # Ping 1 at start
        store.process_gps_ping("T_SEG", 10.7700, 106.7000, "2026-11-10T10:00:00Z")
        # Ping 2 60s later at ~833m (50 km/h) -> passed S1 at 40m offset, even though both pings >150m from S1
        res = store.process_gps_ping("T_SEG", 10.7700, 106.7076, "2026-11-10T10:01:00Z")
        assert "S1" in res["completed_stops"]
        assert "S2" not in res["completed_stops"]

        # Out-of-order test: S1 still PENDING, ping right at S2 must NOT complete S2
        store.create_trip(
            "T_ORDER",
            "V1",
            {"lat": 10.7700, "lng": 106.7000},
            [
                {"order_id": "S1", "lat": 10.7800, "lng": 106.7000},
                {"order_id": "S2", "lat": 10.7700, "lng": 106.7100},
            ],
        )
        res_order = store.process_gps_ping("T_ORDER", 10.7700, 106.7100, "2026-11-10T10:00:00Z")
        assert res_order["completed_stops"] == []
        assert res_order["next_stop"]["order_id"] == "S1"
    finally:
        store.close()


# =====================================================================
# NHÓM 6: Auth & Cleanup
# =====================================================================

def test_group6_delete_trip_api_key_auth(monkeypatch):
    from app.services.trip_state_service import trip_state_service
    trip_state_service.create_trip(
        "TRIP_AUTH_TEST",
        "TRUCK_A",
        {"lat": 10.7691, "lng": 106.7064},
        [{"order_id": "S1", "lat": 10.776, "lng": 106.706}],
    )
    try:
        # A1: Khi không có API_KEY và không có ALLOW_INSECURE_DELETE=1 thì phải từ chối 401
        monkeypatch.delenv("API_KEY", raising=False)
        monkeypatch.delenv("ALLOW_INSECURE_DELETE", raising=False)
        assert client.delete("/api/v1/trips/TRIP_AUTH_TEST").status_code == 401

        monkeypatch.setenv("API_KEY", "secret-key-123")
        assert client.delete("/api/v1/trips/TRIP_AUTH_TEST").status_code == 401
        assert client.delete("/api/v1/trips/TRIP_AUTH_TEST", headers={"X-API-Key": "wrong"}).status_code == 401
        assert client.delete("/api/v1/trips/TRIP_AUTH_TEST", headers={"X-API-Key": "secret-key-123"}).status_code == 204
    finally:
        trip_state_service.delete_trip("TRIP_AUTH_TEST")


def test_a2_post_trips_max_stops_per_trip(monkeypatch):
    from app.services.trip_state_service import trip_state_service

    monkeypatch.setenv("MAX_STOPS_PER_TRIP", "20")
    depot = {"lat": 10.7691, "lng": 106.7064}
    stops_20 = [{"order_id": f"ORD_{i}", "lat": 10.77 + i * 0.001, "lng": 106.70} for i in range(20)]
    stops_21 = [{"order_id": f"ORD_{i}", "lat": 10.77 + i * 0.001, "lng": 106.70} for i in range(21)]

    try:
        res_ok = client.post("/api/v1/trips", json={"trip_id": "TRIP_20_STOPS", "depot": depot, "stops": stops_20})
        assert res_ok.status_code == 201
        res_over = client.post("/api/v1/trips", json={"trip_id": "TRIP_21_STOPS", "depot": depot, "stops": stops_21})
        assert res_over.status_code == 422
    finally:
        trip_state_service.delete_trip("TRIP_20_STOPS")
        trip_state_service.delete_trip("TRIP_21_STOPS")


def test_a3_gps_ping_after_completed_returns_ignored_200():
    from app.services.trip_state_service import trip_state_service

    trip_state_service.create_trip(
        "TRIP_A3_DONE",
        "TRUCK_A3",
        {"lat": 10.7691, "lng": 106.7064},
        [{"order_id": "S1", "lat": 10.7700, "lng": 106.7064}],
    )
    try:
        res1 = client.post("/api/v1/gps/ingest", json={
            "trip_id": "TRIP_A3_DONE",
            "lat": 10.7700,
            "lng": 106.7064,
            "speed_kmh": 25.0,
            "timestamp": "2026-11-10T10:00:00Z",
        })
        assert res1.status_code == 200
        assert res1.json()["ignored"] is False

        res2 = client.post("/api/v1/gps/ingest", json={
            "trip_id": "TRIP_A3_DONE",
            "lat": 10.7710,
            "lng": 106.7064,
            "speed_kmh": 25.0,
            "timestamp": "2026-11-10T10:05:00Z",
        })
        assert res2.status_code == 200
        body2 = res2.json()
        assert body2["ignored"] is True
        assert body2["reason"] == "trip_completed"
        status = client.get("/api/v1/trips/TRIP_A3_DONE/status").json()
        assert status["status"] == "COMPLETED"
    finally:
        trip_state_service.delete_trip("TRIP_A3_DONE")


def test_a4_clean_404_message_and_naive_vs_aware_timestamp_errors():
    res_404 = client.post("/api/v1/gps/ingest", json={
        "trip_id": "MISSING_TRIP_A4",
        "lat": 10.77,
        "lng": 106.70,
        "timestamp": "2026-11-10T10:00:00Z",
    })
    assert res_404.status_code == 404
    detail = res_404.json()["detail"]
    assert not detail.startswith("'") and not detail.endswith("'")

    store = TripStateStore(":memory:")
    try:
        store.create_trip("T_A4", "V1", {"lat": 10.0, "lng": 106.0}, [{"order_id": "S1", "lat": 10.1, "lng": 106.1}])
        store.process_gps_ping("T_A4", 10.01, 106.01, "2026-11-10T10:00:00Z")

        # Naive 10:00 (= 03:00Z) sau aware 10:00Z -> phân biệt rõ thông báo naive UTC+7
        with pytest.raises(ValueError, match="không có múi giờ"):
            store.process_gps_ping("T_A4", 10.02, 106.02, "2026-11-10T10:00:00")

        # Aware 09:00Z sau aware 10:00Z -> thông báo cũ/trùng
        with pytest.raises(ValueError, match="cũ hoặc trùng lặp"):
            store.process_gps_ping("T_A4", 10.02, 106.02, "2026-11-10T09:00:00Z")
    finally:
        store.close()


def test_a5_route_selector_coord_validation_positive_eta_and_isclose_tie_break():
    import route_selector as src_rs

    # Invalid coordinates rejected in both src and app route_selector
    for mod in (src_rs, __import__("app.services.route_selector", fromlist=["RouteCandidate"])):
        for bad_coord in (["abc", 106.0], [999.0, 106.0], [10.0, 181.0], [float("nan"), 106.0], [True, 106.0]):
            with pytest.raises(ValueError):
                mod.RouteCandidate.from_dict({"route_id": "R1", "origin": bad_coord})

        # eta_ml = 0 must be excluded
        res_zero = mod.select_route([
            mod.RouteCandidate(route_id="R_ZERO", eta_ml=0.0, distance_m=100.0),
            mod.RouteCandidate(route_id="R_OK", eta_ml=50.0, distance_m=200.0),
        ])
        assert res_zero.best.route_id == "R_OK"
        assert any(rid == "R_ZERO" for rid, _ in res_zero.excluded)

        # isclose tie-break: 100 vs 100.0000000001 -> tie_broken True, shorter distance wins
        res_tie = mod.select_route([
            mod.RouteCandidate(route_id="R_A", eta_ml=100.0, distance_m=5000.0),
            mod.RouteCandidate(route_id="R_B", eta_ml=100.0000000001, distance_m=3000.0),
        ])
        assert res_tie.tie_broken is True
        assert res_tie.best.route_id == "R_B"


def test_a6_first_ping_uses_depot_segment_for_120s_interval():
    store = TripStateStore(":memory:")
    try:
        # Depot at (10.7700, 106.7000). Stop S1 at ~800m east, 40m north offset.
        # First ping after 120s is ~1600m east (outside 150m of S1, but segment depot->ping1 passes 40m from S1).
        store.create_trip(
            "T_FIRST_120S",
            "V1",
            {"lat": 10.7700, "lng": 106.7000},
            [
                {"order_id": "S1", "lat": 10.77036, "lng": 106.7073},
                {"order_id": "S2", "lat": 10.77036, "lng": 106.7200},
            ],
        )
        res = store.process_gps_ping("T_FIRST_120S", 10.7700, 106.7146, "2026-11-10T10:02:00Z")
        assert "S1" in res["completed_stops"]
        assert "S2" not in res["completed_stops"]
    finally:
        store.close()


def test_part_b_eta_explanation_all_confidence_levels_and_uncertainty():
    from unittest.mock import patch
    import app.services.realtime_eta_service as rt

    stops = [{"order_id": "A", "lat": 10.7843, "lng": 106.7064, "status": "PENDING"}]
    fake_osrm = {
        "success": True,
        "routes": [{
            "distance": 4500.0,
            "duration": 540.0,
            "legs": [{"distance": 4500.0, "duration": 540.0}],
            "geometry": {"type": "LineString", "coordinates": [[106.70, 10.77], [106.71, 10.78]]},
        }],
    }

    with patch.object(rt, "get_route_with_error_handling", return_value=fake_osrm):
        res_high = rt.calculate_realtime_eta_and_risk(
            10.7769, 106.7009, stops, speed_kmh=30.0, timestamp="2026-12-01T17:30:00+07:00"
        )
    exp_high = res_high["eta_explanation"]
    assert exp_high["source"] == "ml"
    assert exp_high["confidence"] == "high"
    assert isinstance(exp_high["ratio_clamped"], bool)
    assert len(exp_high["factors"]) >= 1

    with patch.object(rt, "get_route_with_error_handling", return_value=fake_osrm), patch.object(
        rt, "inspect_eta_prediction", return_value={"ratio_clamped": True, "out_of_domain": False, "is_peak": True}
    ):
        res_med = rt.calculate_realtime_eta_and_risk(
            10.7769, 106.7009, stops, speed_kmh=30.0, timestamp="2026-12-01T17:30:00+07:00", route_id="R1"
        )
    exp_med = res_med["eta_explanation"]
    assert exp_med["confidence"] == "medium"
    assert exp_med["ratio_clamped"] is True
    import json
    from pathlib import Path

    metrics_path = Path(__file__).resolve().parents[2] / "eta_model/models/route_eta_model.metrics.json"
    metrics = json.loads(metrics_path.read_text(encoding="utf-8-sig"))
    loro = metrics["metrics"]["leave_one_route_out"]
    expected_r1 = loro["R1"]["rf_new_ratio"]["mae_min"]

    assert exp_med["uncertainty_min"] is not None
    assert exp_med["uncertainty_min"] == pytest.approx(expected_r1)

    with patch.object(rt, "get_route_with_error_handling", return_value={"success": False, "error": "down"}):
        res_low = rt.calculate_realtime_eta_and_risk(
            10.7769, 106.7009, stops, speed_kmh=5.0, timestamp="2026-12-01T17:30:00+07:00", route_id="R3"
        )
    exp_low = res_low["eta_explanation"]
    assert exp_low["source"] == "osrm_fallback"
    assert exp_low["confidence"] == "low"
    expected_r3 = loro["R3"]["rf_new_ratio"]["mae_min"]
    assert exp_low["uncertainty_min"] is not None
    assert exp_low["uncertainty_min"] == pytest.approx(expected_r3)


def test_part_b_eta_explanation_numeric_range_scales_with_confidence():
    """Audit 12/2026: bên cạnh nhãn confidence low/medium/high, eta_explanation giờ có thêm
    eta_range_min (khoảng ETA số, phút) từ MAE tổng quát của model (metrics.time_split.overall),
    nhân hệ số theo mức confidence — khoảng càng rộng khi confidence càng thấp."""
    from unittest.mock import patch
    import app.services.realtime_eta_service as rt

    stops = [{"order_id": "A", "lat": 10.7843, "lng": 106.7064, "status": "PENDING"}]
    fake_osrm = {
        "success": True,
        "routes": [{
            "distance": 4500.0,
            "duration": 540.0,
            "legs": [{"distance": 4500.0, "duration": 540.0}],
            "geometry": {"type": "LineString", "coordinates": [[106.70, 10.77], [106.71, 10.78]]},
        }],
    }

    with patch.object(rt, "get_route_with_error_handling", return_value=fake_osrm):
        res_high = rt.calculate_realtime_eta_and_risk(
            10.7769, 106.7009, stops, speed_kmh=30.0, timestamp="2026-12-01T17:30:00+07:00"
        )
    exp_high = res_high["eta_explanation"]
    assert exp_high["confidence"] == "high"
    lo_h, hi_h = exp_high["eta_range_min"]
    eta_h = res_high["updated_eta_min"]
    assert lo_h <= eta_h <= hi_h
    width_high = hi_h - lo_h

    with patch.object(rt, "get_route_with_error_handling", return_value={"success": False, "error": "down"}):
        res_low = rt.calculate_realtime_eta_and_risk(
            10.7769, 106.7009, stops, speed_kmh=5.0, timestamp="2026-12-01T17:30:00+07:00"
        )
    exp_low = res_low["eta_explanation"]
    assert exp_low["confidence"] == "low"
    lo_l, hi_l = exp_low["eta_range_min"]
    assert lo_l <= res_low["updated_eta_min"] <= hi_l
    width_low = hi_l - lo_l

    # confidence thấp hơn -> khoảng tin cậy phải rộng hơn (multiplier lớn hơn, cùng MAE gốc)
    assert width_low > width_high
    assert lo_h >= 0.0 and lo_l >= 0.0


def test_part_b_eta_explanation_no_numeric_range_when_metrics_missing():
    """Thiếu file metrics (model chưa train) -> không bịa khoảng tin cậy, chỉ bỏ trường đi."""
    from unittest.mock import patch
    import app.services.realtime_eta_service as rt

    stops = [{"order_id": "A", "lat": 10.7843, "lng": 106.7064, "status": "PENDING"}]
    fake_osrm = {
        "success": True,
        "routes": [{
            "distance": 4500.0,
            "duration": 540.0,
            "legs": [{"distance": 4500.0, "duration": 540.0}],
            "geometry": {"type": "LineString", "coordinates": [[106.70, 10.77], [106.71, 10.78]]},
        }],
    }
    with patch.object(rt, "get_route_with_error_handling", return_value=fake_osrm), \
         patch.object(rt, "get_model_uncertainty_min", return_value=None):
        res = rt.calculate_realtime_eta_and_risk(
            10.7769, 106.7009, stops, speed_kmh=30.0, timestamp="2026-12-01T17:30:00+07:00"
        )
    assert "eta_range_min" not in res["eta_explanation"]


def test_part_b_gps_ingest_includes_eta_explanation_backward_compatible():
    # Trước đây test này còn kiểm tra /routes/predict ở đây; endpoint đó đã gỡ (audit 12/2026),
    # phần còn lại (gps/ingest + trips/status) vẫn giữ nguyên để kiểm tra eta_explanation.
    from app.services.trip_state_service import trip_state_service

    trip_state_service.create_trip(
        "TRIP_PART_B", "V_B", {"lat": 10.7691, "lng": 106.7064}, [{"order_id": "S1", "lat": 10.8021, "lng": 106.6438}]
    )
    try:
        r_ing = client.post("/api/v1/gps/ingest", json={
            "trip_id": "TRIP_PART_B",
            "lat": 10.7769,
            "lng": 106.7009,
            "speed_kmh": 25.0,
            "timestamp": "2026-11-10T10:00:00Z",
        })
        assert r_ing.status_code == 200
        ing_body = r_ing.json()
        assert "updated_eta_min" in ing_body and "remaining_distance_km" in ing_body
        assert ing_body["eta_explanation"]["confidence"] in ("high", "medium", "low")

        r_st = client.get("/api/v1/trips/TRIP_PART_B/status")
        assert r_st.status_code == 200
        assert r_st.json()["eta_explanation"] == ing_body["eta_explanation"]
    finally:
        trip_state_service.delete_trip("TRIP_PART_B")
