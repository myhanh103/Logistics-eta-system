"""
Đường đi dự kiến của chuyến và danh sách điểm GPS để "phát lại" (mô phỏng) chuyến.

- planned_route(): OSRM tính đường kho -> các điểm giao theo đúng thứ tự.
  OSRM lỗi: nối thẳng các điểm (source = FALLBACK_STRAIGHT_LINE).
- replay_points(): lấy mẫu dọc đường dự kiến, cách nhau khoảng step_m mét,
  và chèn đúng tọa độ từng điểm giao để xe chắc chắn "tới" điểm đó
  (backend coi là đã giao khi xe cách điểm dưới 150 m).

Đây là dữ liệu MÔ PHỎNG cho demo, không phải GPS thật.
"""

from __future__ import annotations

import logging
from math import asin, cos, radians, sin, sqrt
from typing import Any, Dict, List

from osm.routing.route_service import get_route_with_error_handling

logger = logging.getLogger(__name__)

SOURCE_OSRM = "OSRM"
SOURCE_STRAIGHT = "FALLBACK_STRAIGHT_LINE"
MAX_REPLAY_POINTS = 150


def _dist_m(a: List[float], b: List[float]) -> float:
    """Khoảng cách (m) giữa hai điểm GeoJSON [lng, lat]."""
    lng1, lat1, lng2, lat2 = map(radians, (a[0], a[1], b[0], b[1]))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 6371000.0 * 2 * asin(sqrt(h))


def planned_route(depot: Dict[str, float], stops: List[Dict[str, Any]]) -> Dict[str, Any]:
    points = [depot] + list(stops)
    result = get_route_with_error_handling([(p["lng"], p["lat"]) for p in points])
    if result.get("success") and result.get("routes"):
        route = result["routes"][0]
        if route.get("geometry", {}).get("coordinates"):
            return {
                "geometry": route["geometry"],
                "distance_km": round(route["distance"] / 1000.0, 2),
                "osrm_duration_min": round(route["duration"] / 60.0, 1),
                "source": SOURCE_OSRM,
            }
    logger.warning("OSRM không tính được đường dự kiến: %s", result.get("error"))
    coords = [[p["lng"], p["lat"]] for p in points]
    return {
        "geometry": {"type": "LineString", "coordinates": coords},
        "distance_km": round(sum(_dist_m(a, b) for a, b in zip(coords, coords[1:])) / 1000.0, 2),
        "osrm_duration_min": None,
        "source": SOURCE_STRAIGHT,
    }


def _resample(coords: List[List[float]], step_m: float) -> List[List[float]]:
    """Điểm cách đều ~step_m dọc đường (luôn giữ điểm đầu và cuối)."""
    out = [coords[0]]
    carried = 0.0
    for a, b in zip(coords, coords[1:]):
        seg = _dist_m(a, b)
        if seg == 0:
            continue
        pos = step_m - carried
        while pos <= seg:
            t = pos / seg
            out.append([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])
            pos += step_m
        carried = (carried + seg) % step_m
    if out[-1] != coords[-1]:
        out.append(coords[-1])
    return out


def replay_points(geometry: Dict[str, Any], stops: List[Dict[str, Any]], step_m: float = 200.0) -> List[Dict[str, Any]]:
    """
    Trả về [{lat, lng, distance_m, stop_order_id}] theo thứ tự xe chạy.
    distance_m = quãng đường từ điểm trước (để tính thời gian giả theo tốc độ).
    """
    coords = [list(c[:2]) for c in (geometry or {}).get("coordinates") or []]
    if len(coords) < 2:
        return []
    total = sum(_dist_m(a, b) for a, b in zip(coords, coords[1:]))
    step_m = max(step_m, total / MAX_REPLAY_POINTS)
    path = _resample(coords, step_m)

    # Chèn tọa độ điểm giao vào sau điểm gần nhất trên đường, giữ đúng thứ tự giao
    inserts: Dict[int, List[Dict[str, Any]]] = {}
    start = 0
    for stop in stops:
        target = [stop["lng"], stop["lat"]]
        idx = min(range(start, len(path)), key=lambda i: _dist_m(path[i], target))
        inserts.setdefault(idx, []).append(stop)
        start = idx

    points: List[Dict[str, Any]] = []
    prev = None
    for i, c in enumerate(path):
        seq = [(c, None)] + [([s["lng"], s["lat"]], s["order_id"]) for s in inserts.get(i, [])]
        for coord, order_id in seq:
            dist = _dist_m(prev, coord) if prev else 0.0
            if prev and dist < 1.0 and order_id is None:
                continue
            points.append({"lat": round(coord[1], 6), "lng": round(coord[0], 6),
                           "distance_m": round(dist, 1), "stop_order_id": order_id})
            prev = coord
    return points
