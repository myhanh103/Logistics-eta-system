from __future__ import annotations

import gzip
import json
import math
import os
import sqlite3
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

DEFAULT_PATH = Path(__file__).resolve().parent / "data" / "vn_geo_quality.sqlite"
DETAIL_ZOOM, COARSE_ZOOM = 13, 8
WATER_MARGIN_M = 20.0
COMMUNE_TOLERANCE_M = 50.0
PROVINCE_TOLERANCE_M = 2000.0

_lock = threading.Lock()
_con: Optional[sqlite3.Connection] = None
_con_path: Optional[str] = None


@dataclass(frozen=True)
class GeoCheck:
    ok: bool
    reason: Optional[str] = None
    message: Optional[str] = None
    province: Optional[str] = None
    commune: Optional[str] = None
    detailed: bool = False


def data_path() -> Path:
    return Path(os.environ.get("EXT_GEO_DATA_PATH") or DEFAULT_PATH)


def enabled() -> bool:
    return os.environ.get("EXT_GEO_CHECK", "1").strip() != "0" and data_path().is_file()


def _service_provinces() -> List[str]:
    raw = os.environ.get("EXT_SERVICE_PROVINCES", "")
    return [_norm(p) for p in raw.split(",") if p.strip()]


def _norm(name: Optional[str]) -> str:
    s = (name or "").strip().lower()
    for prefix in ("thành phố ", "tp. ", "tp.", "tp ", "tỉnh "):
        if s.startswith(prefix):
            s = s[len(prefix):]
    return s.strip()


def _tile(zoom: int, key: str):
    global _con, _con_path
    path = str(data_path())
    with _lock:
        if _con is None or _con_path != path:
            if _con is not None:
                _con.close()
            _con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
            _con_path = path
            _cached_tile.cache_clear()
    return _cached_tile(path, zoom, key)


@lru_cache(maxsize=512)
def _cached_tile(path: str, zoom: int, key: str):
    with _lock:
        row = _con.execute("SELECT data FROM tiles WHERE zoom = ? AND key = ?", (zoom, key)).fetchone()
    return json.loads(gzip.decompress(row[0])) if row else None


def _tile_pos(lat: float, lng: float, zoom: int, extent: int = 4096):
    n = 2 ** zoom
    fx = (lng + 180.0) / 360.0 * n
    fy = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n
    x, y = int(fx), int(fy)
    m_per_unit = math.cos(math.radians(lat)) * 2 * math.pi * 6378137.0 / (n * extent)
    return f"{x}/{y}", (fx - x) * extent, (fy - y) * extent, m_per_unit


def _inside(px: float, py: float, rings: Sequence[Sequence[Sequence[int]]]) -> bool:
    inside = False
    for ring in rings:
        n = len(ring)
        for i in range(n):
            x1, y1 = ring[i]
            x2, y2 = ring[(i + 1) % n]
            if (y1 > py) != (y2 > py) and px < (x2 - x1) * (py - y1) / (y2 - y1) + x1:
                inside = not inside
    return inside


def _edge_dist(px: float, py: float, rings: Iterable[Sequence[Sequence[int]]]) -> float:
    best = float("inf")
    for ring in rings:
        n = len(ring)
        for i in range(n):
            ax, ay = ring[i]
            bx, by = ring[(i + 1) % n]
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy
            t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
            best = min(best, math.hypot(px - (ax + t * dx), py - (ay + t * dy)))
    return best


def _bbox_hit(px: float, py: float, rings, pad: float) -> bool:
    outer = rings[0]
    xs = [p[0] for p in outer]
    ys = [p[1] for p in outer]
    return min(xs) - pad <= px <= max(xs) + pad and min(ys) - pad <= py <= max(ys) + pad


def _reject(reason: str, message: str, **kw) -> GeoCheck:
    return GeoCheck(False, reason, message, **kw)


def check_delivery_point(lat: float, lng: float) -> GeoCheck:
    if abs(lat) < 1e-6 and abs(lng) < 1e-6:
        return _reject("null_island", "Toạ độ (0, 0) không hợp lệ: có thể thiết bị/ứng dụng chưa lấy được vị trí")
    if not enabled():
        return GeoCheck(True)

    province = commune = None
    detailed = False
    key, px, py, mpu = _tile_pos(lat, lng, DETAIL_ZOOM)
    tile = _tile(DETAIL_ZOOM, key)
    if tile:
        detailed = True
        margin = WATER_MARGIN_M / mpu
        for rings in tile.get("water", []):
            if _bbox_hit(px, py, rings, 0) and _inside(px, py, rings) and _edge_dist(px, py, rings) >= margin:
                return _reject("in_water", "Toạ độ nằm trên mặt nước (sông, kênh, hồ hoặc biển) theo bản đồ — "
                               "vui lòng chọn lại vị trí trên bờ", detailed=True)
        communes = tile.get("communes", [])
        hit = next((c for c in communes if _bbox_hit(px, py, c["rings"], 0) and _inside(px, py, c["rings"])), None)
        if hit is None:
            tol = COMMUNE_TOLERANCE_M / mpu
            near = [c for c in communes if _bbox_hit(px, py, c["rings"], tol) and _edge_dist(px, py, c["rings"]) <= tol]
            if not near:
                return _reject("outside_admin", "Toạ độ không thuộc phường/xã nào trong dữ liệu bản đồ — "
                               "có thể ngoài biển hoặc nhập sai toạ độ", detailed=True)
            hit = near[0]
        province, commune = hit.get("province"), hit.get("name")
    else:
        key, px, py, mpu = _tile_pos(lat, lng, COARSE_ZOOM)
        tile = _tile(COARSE_ZOOM, key) or {"provinces": []}
        provinces = tile.get("provinces", [])
        hit = next((p for p in provinces if _bbox_hit(px, py, p["rings"], 0) and _inside(px, py, p["rings"])), None)
        if hit is not None:
            province = hit.get("name")
        else:
            tol = PROVINCE_TOLERANCE_M / mpu
            if not any(_bbox_hit(px, py, p["rings"], tol) and _edge_dist(px, py, p["rings"]) <= tol for p in provinces):
                return _reject("outside_admin", "Toạ độ không thuộc tỉnh/thành nào của Việt Nam trong dữ liệu bản đồ "
                               "— có thể nhầm vĩ độ/kinh độ, sai dấu hoặc sai dấu thập phân")

    allowed = _service_provinces()
    if allowed and province is not None and _norm(province) not in allowed:
        return _reject("outside_service_area", f"Địa điểm thuộc {province}, ngoài khu vực phục vụ",
                       province=province, commune=commune, detailed=detailed)
    return GeoCheck(True, province=province, commune=commune, detailed=detailed)
