import pytest

from logistics.core import geo
from logistics.core.geo import distance_to_segment_m
from logistics.features.tracking import realtime_eta_service, trip_replay_service, trip_state_service


def test_haversine_km_pinned_values():
    assert geo.EARTH_RADIUS_KM == 6371.0088
    assert geo.haversine_km(10.7725, 106.6980, 10.7770, 106.6953) == pytest.approx(0.5808, abs=1e-3)
    assert geo.haversine_km(10.7725, 106.6980, 21.0285, 105.8542) == pytest.approx(1143.97, abs=0.05)
    assert geo.haversine_km(10.0, 106.0, 10.0, 106.0) == 0.0


def test_other_modules_reuse_the_same_function():
    assert realtime_eta_service.haversine_km is geo.haversine_km
    assert trip_state_service.haversine is geo.haversine_km
    a, b = [106.6980, 10.7725], [106.6953, 10.7770]
    assert trip_replay_service._dist_m(a, b) == pytest.approx(geo.haversine_km(10.7725, 106.6980, 10.7770, 106.6953) * 1000)


def test_distance_to_segment_handles_points_beside_and_beyond_it():
    start, end = (10.0, 106.0), (10.0, 106.01)
    assert distance_to_segment_m((10.0, 106.005), start, end) == pytest.approx(0, abs=1e-3)
    assert distance_to_segment_m((10.001, 106.005), start, end) == pytest.approx(111, abs=0.5)
    assert distance_to_segment_m((10.0, 106.02), start, end) == pytest.approx(1093, abs=2)
    assert distance_to_segment_m((10.001, 106.0), start, start) == pytest.approx(111, abs=0.5)
