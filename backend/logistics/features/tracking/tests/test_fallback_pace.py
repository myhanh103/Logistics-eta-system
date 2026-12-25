import pytest

from logistics.features.tracking import realtime_eta_service as R
from logistics.features.tracking.realtime_eta_service import (
    calculate_realtime_eta_and_risk, haversine_km, observed_fallback_speed_kmh,
)
from logistics.features.tracking.trip_state_service import TripStateStore

DEPOT = {"lat": 10.7700, "lng": 106.7000}
A = {"order_id": "A", "lat": 10.7880, "lng": 106.7000, "service_s": 300.0}
B = {"order_id": "B", "lat": 10.8060, "lng": 106.7000, "service_s": 300.0}


def _trip(completed_at, departed_at="2026-11-10T08:00:00+07:00"):
    return {"depot": DEPOT, "departed_at": departed_at,
            "stops": [{**A, "status": "COMPLETED", "completed_at": completed_at}, {**B, "status": "PENDING"}]}


def test_no_pace_until_first_stop_is_delivered():
    assert observed_fallback_speed_kmh({"depot": DEPOT, "departed_at": "2026-11-10T08:00:00+07:00",
                                        "stops": [{**A, "status": "PENDING"}]}) is None
    assert observed_fallback_speed_kmh(_trip("2026-11-10T08:30:00+07:00", departed_at=None)) is None


def test_slow_trip_blends_observed_pace_with_prior():
    km = haversine_km(DEPOT["lat"], DEPOT["lng"], A["lat"], A["lng"])
    prior = R.ROAD_FACTOR / R.FALLBACK_SPEED_KMH * 60.0
    expected = R.ROAD_FACTOR * 60.0 / ((prior * R.PACE_PRIOR_KM + 30.0) / (R.PACE_PRIOR_KM + km))
    speed = observed_fallback_speed_kmh(_trip("2026-11-10T08:30:00+07:00"))
    assert speed == pytest.approx(expected) and speed < R.FALLBACK_SPEED_KMH


def test_service_time_of_earlier_stops_is_not_counted_as_driving():
    trip = _trip("2026-11-10T08:30:00+07:00")
    trip["stops"].insert(0, {"order_id": "Z", "lat": 10.7790, "lng": 106.7000, "service_s": 600.0,
                             "status": "COMPLETED", "completed_at": "2026-11-10T08:10:00+07:00"})
    with_dwell = observed_fallback_speed_kmh(trip)
    trip["stops"][0]["service_s"] = 0.0
    assert with_dwell > observed_fallback_speed_kmh(trip)


def test_absurd_clock_is_clamped():
    lo, hi = R.PACE_SPEED_BOUNDS_KMH
    assert observed_fallback_speed_kmh(_trip("2026-11-10T07:00:00+07:00")) <= hi
    assert observed_fallback_speed_kmh(_trip("2026-11-11T08:00:00+07:00")) == lo


def test_fallback_eta_uses_given_speed():
    args = (DEPOT["lat"], DEPOT["lng"], [A], None, "2026-11-10T08:00:00+07:00")
    base = calculate_realtime_eta_and_risk(*args)
    slow = calculate_realtime_eta_and_risk(*args, fallback_speed_kmh=R.FALLBACK_SPEED_KMH / 2)
    assert base["source"] == slow["source"] == R.SOURCE_FALLBACK
    assert slow["updated_eta_min"] == pytest.approx(2 * base["updated_eta_min"], abs=0.15)
    assert any("nhịp chạy thực tế" in f for f in slow["eta_explanation"]["factors"])


def test_departure_is_first_ping_outside_depot_radius_and_reset_clears_it():
    store = TripStateStore(":memory:")
    store.create_trip("T", "VH", dict(DEPOT), [dict(A), dict(B)])
    store.process_gps_ping("T", 10.7705, 106.7000, "2026-11-10T07:40:00+07:00")
    assert "departed_at" not in store.get_trip("T")
    store.process_gps_ping("T", 10.7750, 106.7000, "2026-11-10T08:00:00+07:00")
    store.process_gps_ping("T", 10.7800, 106.7000, "2026-11-10T08:05:00+07:00")
    assert store.get_trip("T")["departed_at"] == "2026-11-10T08:00:00+07:00"
    store.reset_trip("T")
    assert "departed_at" not in store.get_trip("T")
    store.close()
