"""Sinh nhiều tuyến ứng viên: OSRM alternatives + điểm trung gian (OSRM giả lập)."""

from unittest.mock import patch

import pytest

import app  # noqa: F401  (đưa thư mục gốc repo vào sys.path để import osm/)
import osm.routing.candidate_routes as cr

ORIGIN = {"lat": 10.773233, "lng": 106.697935}
DEST = {"lat": 10.79482, "lng": 106.72195}


def line(*points, km=4.0, minutes=10.0):
    return {"distance": km * 1000, "duration": minutes * 60,
            "geometry": {"type": "LineString", "coordinates": [list(p) for p in points]}}


def straight(n=40, shift=0.0):
    """Tuyến gần như thẳng từ ORIGIN tới DEST, lệch ngang `shift` độ ở giữa."""
    pts = []
    for i in range(n + 1):
        t = i / n
        bump = shift * (1 - abs(2 * t - 1))
        pts.append((ORIGIN["lng"] + (DEST["lng"] - ORIGIN["lng"]) * t - bump,
                    ORIGIN["lat"] + (DEST["lat"] - ORIGIN["lat"]) * t + bump))
    return pts


def fake_osrm(base_routes, via_route_factory):
    def _route(points, alternatives=0):
        if len(points) == 2:
            return base_routes
        return via_route_factory(points[1])
    return _route


def test_returns_osrm_alternatives_when_enough():
    base = [line(*straight(), minutes=10), line(*straight(shift=0.01), minutes=11),
            line(*straight(shift=-0.01), minutes=12)]
    with patch.object(cr, "_osrm_route", side_effect=fake_osrm(base, lambda v: [])):
        routes = cr.get_candidate_routes(ORIGIN, DEST)
    assert [r["route_id"] for r in routes] == ["R01", "R02", "R03"]
    assert all(r["candidate_type"] == "osrm" for r in routes)


def test_adds_via_point_routes_when_osrm_returns_one():
    base = [line(*straight(), minutes=10)]
    shifts = iter([0.01, -0.01, 0.012, -0.012, 0.008, -0.008])
    with patch.object(cr, "_osrm_route",
                      side_effect=fake_osrm(base, lambda v: [line(*straight(shift=next(shifts)), minutes=12)])):
        routes = cr.get_candidate_routes(ORIGIN, DEST)
    assert len(routes) == 3
    assert routes[0]["candidate_type"] == "osrm"
    assert {r["candidate_type"] for r in routes[1:]} == {"via_point"}
    assert routes == sorted(routes, key=lambda r: r["osrm_duration_min"])


def test_drops_duplicate_and_long_detour_routes():
    base = [line(*straight(), minutes=10)]
    candidates = iter([
        line(*straight(shift=0.0001), minutes=10.5),   # gần như trùng tuyến chính -> bỏ
        line(*straight(shift=0.02), minutes=30),       # vòng quá xa (3 lần) -> bỏ
        line(*straight(shift=0.01), minutes=12),       # hợp lệ
    ] + [[]] * 3)
    with patch.object(cr, "_osrm_route",
                      side_effect=fake_osrm(base, lambda v: (lambda c: [c] if c else [])(next(candidates)))):
        routes = cr.get_candidate_routes(ORIGIN, DEST)
    assert [r["osrm_duration_min"] for r in routes] == [10.0, 12.0]


def test_raises_when_osrm_unavailable():
    with patch.object(cr, "_osrm_route", return_value=[]):
        with pytest.raises(RuntimeError):
            cr.get_candidate_routes(ORIGIN, DEST)


def test_via_points_are_beside_the_straight_line():
    points = cr.via_points(ORIGIN, DEST)
    assert len(points) == 2 * len(cr.VIA_POSITIONS)
    straight_m = cr._meters_between(ORIGIN["lat"], ORIGIN["lng"], DEST["lat"], DEST["lng"])
    for lon, lat in points:
        # điểm trung gian không quá xa hai đầu (trong khoảng quãng đường + độ lệch tối đa)
        assert cr._meters_between(ORIGIN["lat"], ORIGIN["lng"], lat, lon) < straight_m + cr.MAX_OFFSET_M
