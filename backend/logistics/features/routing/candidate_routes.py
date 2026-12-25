from __future__ import annotations

import logging
import math
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List

import requests

from logistics.features.routing.osrm_cache import osrm_get
from logistics.features.routing.osrm_config import osrm_service_url

logger = logging.getLogger(__name__)

MAX_CANDIDATES = 3
MAX_DETOUR_RATIO = 1.6
OVERLAP_THRESHOLD = 0.8
NEAR_METERS = 60
OFFSET_RATIO, MIN_OFFSET_M, MAX_OFFSET_M = 0.25, 400, 2000
VIA_POSITIONS = (0.5, 0.35, 0.65)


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
    coords = ";".join(f"{lon},{lat}" for lon, lat in points)
    params = {"overview": "full", "geometries": "geojson",
              "alternatives": str(alternatives) if alternatives else "false"}
    try:
        status, data = osrm_get(f"{osrm_service_url('route')}/{coords}", params=params)
    except (requests.RequestException, ValueError):
        logger.warning("OSRM lỗi khi tìm tuyến ứng viên", exc_info=True)
        return []
    if status != 200 or not isinstance(data, dict):
        logger.warning("OSRM trả HTTP %s / dữ liệu không hợp lệ khi tìm tuyến ứng viên", status)
        return []
    return data.get("routes", []) if data.get("code") == "Ok" else []


def via_points(origin: Dict[str, float], destination: Dict[str, float]) -> List[tuple]:
    lat0 = math.radians((origin["lat"] + destination["lat"]) / 2)
    m_per_deg_lat = 111_320.0
    m_per_deg_lon = 111_320.0 * math.cos(lat0)
    dx = (destination["lng"] - origin["lng"]) * m_per_deg_lon
    dy = (destination["lat"] - origin["lat"]) * m_per_deg_lat
    length = math.hypot(dx, dy)
    if length < 1:
        return []
    offset = min(max(length * OFFSET_RATIO, MIN_OFFSET_M), MAX_OFFSET_M)
    nx, ny = -dy / length, dx / length

    points = []
    for t in VIA_POSITIONS:
        for side in (1, -1):
            x = origin["lng"] * m_per_deg_lon + dx * t + side * nx * offset
            y = origin["lat"] * m_per_deg_lat + dy * t + side * ny * offset
            points.append((x / m_per_deg_lon, y / m_per_deg_lat))
    return points


def overlap_ratio(route_a: dict, route_b: dict) -> float:
    a = route_a["geometry"]["coordinates"]
    b = route_b["geometry"]["coordinates"]
    if not a or not b:
        return 0.0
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
