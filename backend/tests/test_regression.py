import pytest

from logistics.core.geo import haversine_km
from logistics.features.fleet import zones_service
from logistics.features.tracking.risk_model.inference import adjusted_level


@pytest.mark.parametrize("origin, destination, expected_km", [
    ((10.7725, 106.6980), (10.7770, 106.6953), 0.5808),
    ((10.7725, 106.6980), (10.7725, 106.6980), 0.0),
    ((10.7725, 106.6980), (21.0285, 105.8542), 1143.9694),
])
def test_haversine_distance_is_pinned(origin, destination, expected_km):
    got = haversine_km(*origin, *destination)
    assert got == pytest.approx(expected_km, abs=1e-3), (
        f"Khoảng cách Haversine đổi từ {expected_km} km thành {got} km — nếu đây là thay đổi công "
        f"thức có chủ đích, cập nhật lại giá trị PIN trong test này, không chỉ sửa cho qua."
    )


def test_zone_violation_detection_is_pinned(db):
    zones_service.create_zone(db, name="Khu trung tâm cấm tải", vehicle_types=["TRUCK"],
                              center_lat=10.7725, center_lng=106.6980, radius_m=500)

    points = [
        ("don_trong_vung", 10.7726, 106.6981),
        ("don_xa_vung", 10.8200, 106.7500),
    ]

    violations = zones_service.find_violations(db, "TRUCK", points)
    assert len(violations) == 1
    v = violations[0]
    assert v["point"] == "don_trong_vung"
    assert v["zone"] == "Khu trung tâm cấm tải"
    assert v["distance_m"] == pytest.approx(15.6, abs=0.5)

    assert zones_service.find_violations(db, "MOTORBIKE", points) == []


class _FixedQuantileModel:
    def __init__(self, minutes):
        self.minutes = minutes

    def predict(self, _row):
        return [self.minutes]


@pytest.mark.parametrize("predicted_minutes, minutes_until_deadline, expected_level", [
    (9, 15, "on_time"),
    (11, 15, "at_risk"),
    (10, 15, "on_time"),
])
def test_risk_model_quantile_threshold_is_pinned(monkeypatch, predicted_minutes, minutes_until_deadline,
                                                 expected_level):
    from logistics.features.tracking import risk_model
    from datetime import datetime, timedelta, timezone

    monkeypatch.setattr(risk_model, "enabled", lambda: True)
    monkeypatch.setattr(risk_model, "load",
                        lambda: {"model": _FixedQuantileModel(predicted_minutes), "features": risk_model.FEATURES})

    now = datetime.now(timezone.utc)
    deadline = now + timedelta(minutes=minutes_until_deadline)
    level = adjusted_level("on_time", eta_min=10.0, dist_km=5.0, speed_kmh=30.0, hour=9.0, n_rem=2,
                           slow_warning=False, now=now, deadline=deadline)
    assert level == expected_level


def test_haversine_uses_mean_earth_radius():
    from logistics.core import geo
    assert geo.EARTH_RADIUS_KM == 6371.0088
