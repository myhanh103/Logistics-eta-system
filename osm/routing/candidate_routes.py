"""
Sinh nhiều tuyến ứng viên giữa 2 điểm cho POST /api/v1/routes/compare.

OSRM chỉ trả "tuyến thay thế" khi tìm được đường khác đủ hợp lý; với quãng
ngắn trong nội thành thường chỉ có 1 tuyến. Để người điều phối có lựa chọn:

  1. Gọi OSRM xin tối đa 3 phương án (alternatives=3).
  2. Còn thiếu: cho OSRM đi qua một ĐIỂM TRUNG GIAN lệch sang trái/phải
     đường thẳng nối 2 điểm (ở giữa, 1/3, 2/3 quãng đường) để ép ra đường khác.
  3. Lọc bỏ tuyến trùng (>= 80% đoạn đường nằm sát tuyến đã có) và tuyến vòng
     quá xa (thời gian OSRM > 1,6 lần tuyến nhanh nhất).

Mỗi tuyến có "candidate_type": "osrm" (OSRM tự tìm) hoặc "via_point" (đi qua
điểm trung gian).
"""

from __future__ import annotations

import math
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List

import requests

from osm.routing.osrm_cache import osrm_get
from osm.routing.osrm_config import osrm_service_url

MAX_CANDIDATES = 3            # số tuyến tối đa trả về
MAX_DETOUR_RATIO = 1.6        # bỏ tuyến chậm hơn 1,6 lần tuyến nhanh nhất (theo OSRM)
OVERLAP_THRESHOLD = 0.8       # trùng >= 80% -> coi là cùng một tuyến
NEAR_METERS = 60              # điểm cách tuyến kia < 60 m coi là "trùng"
# Độ lệch điểm trung gian = 25% quãng đường thẳng, trong khoảng 400 m - 2 km
OFFSET_RATIO, MIN_OFFSET_M, MAX_OFFSET_M = 0.25, 400, 2000
VIA_POSITIONS = (0.5, 0.35, 0.65)
REQUEST_TIMEOUT_S = 10


def _meters_between(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(h))


def _normalize(route: dict, candidate_type: str) -> dict:
    return {
        "distance_km": round(route["distance"] / 1000, 2),
        "osrm_duration_min": round(route["duration"] / 60, 2),
        "geometry": route["geometry"],
        "candidate_type": candidate_type,
    }


def _osrm_route(points: List[tuple], alternatives: int = 0) -> List[dict]:
    """points: [(lon, lat), ...]. Trả danh sách route thô của OSRM, lỗi thì []."""
    coords = ";".join(f"{lon},{lat}" for lon, lat in points)
    params = {"overview": "full", "geometries": "geojson",
              "alternatives": str(alternatives) if alternatives else "false"}
    try:
        status, data = osrm_get(f"{osrm_service_url('route')}/{coords}", params=params, timeout=REQUEST_TIMEOUT_S)
    except (requests.RequestException, ValueError):
        return []
    if status != 200 or not isinstance(data, dict):
        return []
    return data.get("routes", []) if data.get("code") == "Ok" else []


def via_points(origin: Dict[str, float], destination: Dict[str, float]) -> List[tuple]:
    """Các điểm trung gian lệch trái/phải đường thẳng nối 2 điểm, dạng (lon, lat)."""
    lat0 = math.radians((origin["lat"] + destination["lat"]) / 2)
    m_per_deg_lat = 111_320.0
    m_per_deg_lon = 111_320.0 * math.cos(lat0)
    dx = (destination["lng"] - origin["lng"]) * m_per_deg_lon   # mét theo hướng đông
    dy = (destination["lat"] - origin["lat"]) * m_per_deg_lat   # mét theo hướng bắc
    length = math.hypot(dx, dy)
    if length < 1:
        return []
    offset = min(max(length * OFFSET_RATIO, MIN_OFFSET_M), MAX_OFFSET_M)
    nx, ny = -dy / length, dx / length                          # pháp tuyến (vuông góc)

    points = []
    for t in VIA_POSITIONS:
        for side in (1, -1):
            x = origin["lng"] * m_per_deg_lon + dx * t + side * nx * offset
            y = origin["lat"] * m_per_deg_lat + dy * t + side * ny * offset
            points.append((x / m_per_deg_lon, y / m_per_deg_lat))
    return points


def overlap_ratio(route_a: dict, route_b: dict) -> float:
    """Tỷ lệ điểm của tuyến A nằm sát (< NEAR_METERS) tuyến B."""
    a = route_a["geometry"]["coordinates"]
    b = route_b["geometry"]["coordinates"]
    if not a or not b:
        return 0.0
    # Lấy mẫu bớt điểm cho nhanh (tuyến dài có hàng nghìn điểm)
    a = a[::max(1, len(a) // 150)]
    b = b[::max(1, len(b) // 400)]
    near = sum(
        1 for lon, lat in a
        if any(_meters_between(lat, lon, lat2, lon2) < NEAR_METERS for lon2, lat2 in b)
    )
    return near / len(a)


def _is_new(candidate: dict, chosen: List[dict]) -> bool:
    for existing in chosen:
        if (overlap_ratio(candidate, existing) >= OVERLAP_THRESHOLD
                and overlap_ratio(existing, candidate) >= OVERLAP_THRESHOLD):
            return False
    return True


def get_candidate_routes(origin: Dict[str, float], destination: Dict[str, float],
                         max_candidates: int = MAX_CANDIDATES) -> List[dict]:
    """
    origin, destination: {"lat": .., "lng": ..}.
    Trả tối đa max_candidates tuyến, sắp theo thời gian OSRM tăng dần, có route_id R01, R02...
    Raise RuntimeError nếu OSRM không tìm được tuyến nào.
    """
    start, end = (origin["lng"], origin["lat"]), (destination["lng"], destination["lat"])
    base = _osrm_route([start, end], alternatives=3)
    if not base:
        raise RuntimeError("OSRM không tìm được tuyến giữa hai điểm (hoặc không kết nối được OSRM).")

    chosen: List[dict] = []
    for route in base:
        candidate = _normalize(route, "osrm")
        if _is_new(candidate, chosen):
            chosen.append(candidate)
        if len(chosen) >= max_candidates:
            break

    if len(chosen) < max_candidates:
        fastest = min(r["osrm_duration_min"] for r in chosen)
        vias = via_points(origin, destination)
        # Gọi song song để không làm API chậm thêm nhiều
        with ThreadPoolExecutor(max_workers=min(6, len(vias) or 1)) as pool:
            results = list(pool.map(lambda via: _osrm_route([start, via, end]), vias))
        extra = [_normalize(r[0], "via_point") for r in results if r]
        extra.sort(key=lambda r: r["osrm_duration_min"])
        for candidate in extra:
            if len(chosen) >= max_candidates:
                break
            if candidate["osrm_duration_min"] > fastest * MAX_DETOUR_RATIO:
                continue
            if _is_new(candidate, chosen):
                chosen.append(candidate)

    chosen.sort(key=lambda r: r["osrm_duration_min"])
    for index, route in enumerate(chosen, start=1):
        route["route_id"] = f"R{index:02d}"
    return chosen
