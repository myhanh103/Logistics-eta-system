"""route_selector.py - Chọn tuyến tối ưu từ danh sách tuyến ứng viên.

Quy tắc đã thống nhất:
  1. Mỗi tuyến có ETA do mô hình ML dự đoán (eta_ml). Nếu ETA ML thiếu hoặc
     không hợp lệ (None, NaN, âm, vô cực) thì dùng ETA của OSRM (eta_osrm).
  2. Chọn tuyến có ETA thấp nhất.
  3. ETA bằng nhau -> ưu tiên tuyến ngắn hơn (distance_m), sau đó theo route_id
     (để kết quả luôn xác định, không phụ thuộc thứ tự đầu vào).
  4. Tuyến không đi được (drivable=False) hoặc không có ETA nào dùng được bị loại.
  5. Không còn tuyến hợp lệ -> ném NoValidRouteError.

Fallback OSRM thật (select_route_with_fallback)
  - Chỉ gọi OSRM Route API cho tuyến thiếu cả eta_ml lẫn eta_osrm và có đủ
    origin, destination (lat, lon); tuyến đã có ETA không bao giờ bị gọi API.
  - Lỗi OSRM không bị che giấu: tuyến đó bị loại kèm lý do "OSRM lỗi: ..." và có
    cảnh báo trong kết quả.

Đơn vị: ETA tính bằng giây, khoảng cách tính bằng mét.
"""
from __future__ import annotations

from functools import cmp_to_key
import math
import numbers
from dataclasses import dataclass, field, replace
from typing import Any, Dict, Iterable, List, Optional, Tuple

from osrm_client import OsrmError

SOURCE_ML = "ml"
SOURCE_OSRM = "osrm"
_TIE_TOL = 1e-6

Coord = Tuple[float, float]


class NoValidRouteError(ValueError):
    """Không có tuyến nào hợp lệ để chọn."""


def _as_coord(value: Any) -> Optional[Coord]:
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and len(value) == 2:
        raw_lat, raw_lon = value[0], value[1]
        if (
            isinstance(raw_lat, bool)
            or isinstance(raw_lon, bool)
            or not isinstance(raw_lat, numbers.Real)
            or not isinstance(raw_lon, numbers.Real)
        ):
            raise ValueError(f"Toạ độ phải là cặp số (lat, lon): {value!r}")
        lat, lon = float(raw_lat), float(raw_lon)
        if not (math.isfinite(lat) and math.isfinite(lon)):
            raise ValueError(f"Toạ độ phải là số hữu hạn: {value!r}")
        if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
            raise ValueError(f"Toạ độ ngoài phạm vi hợp lệ lat[-90,90], lng[-180,180]: {value!r}")
        return (lat, lon)
    raise ValueError(f"Toạ độ phải là (lat, lon): {value!r}")


def _parse_drivable(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, int) and val in (0, 1):
        return bool(val)
    if isinstance(val, str):
        lowered = val.strip().lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
    raise ValueError(f"Giá trị drivable không hợp lệ: {val!r}")


@dataclass(frozen=True)
class RouteCandidate:
    route_id: str
    eta_ml: Optional[float] = None
    eta_osrm: Optional[float] = None
    distance_m: Optional[float] = None
    drivable: bool = True
    origin: Optional[Coord] = None
    destination: Optional[Coord] = None

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RouteCandidate":
        raw_id = d.get("route_id")
        if raw_id is None or not str(raw_id).strip():
            raise ValueError("route_id không được rỗng hoặc None")
        drivable = _parse_drivable(d.get("drivable", True)) if "drivable" in d else True
        return cls(
            route_id=str(raw_id).strip(),
            eta_ml=d.get("eta_ml"),
            eta_osrm=d.get("eta_osrm"),
            distance_m=d.get("distance_m"),
            drivable=drivable,
            origin=_as_coord(d.get("origin")),
            destination=_as_coord(d.get("destination")),
        )


@dataclass(frozen=True)
class RankedRoute:
    route_id: str
    eta_s: float
    source: str
    distance_m: Optional[float]


@dataclass
class SelectionResult:
    best: RankedRoute
    ranking: List[RankedRoute]
    excluded: List[Tuple[str, str]] = field(default_factory=list)
    tie_broken: bool = False
    warnings: List[str] = field(default_factory=list)


def _valid_number(x: Any) -> bool:
    if x is None or isinstance(x, bool) or not isinstance(x, numbers.Real):
        return False
    v = float(x)
    return math.isfinite(v) and v >= 0


def _valid_eta(x: Any) -> bool:
    if x is None or isinstance(x, bool) or not isinstance(x, numbers.Real):
        return False
    v = float(x)
    return math.isfinite(v) and v > 0


def resolve_eta(c: RouteCandidate) -> Tuple[Optional[float], Optional[str]]:
    """Trả về (eta, nguồn). Ưu tiên ML, fallback OSRM, không có thì (None, None)."""
    if _valid_eta(c.eta_ml):
        return float(c.eta_ml), SOURCE_ML
    if _valid_eta(c.eta_osrm):
        return float(c.eta_osrm), SOURCE_OSRM
    return None, None


def needs_osrm_fallback(c: RouteCandidate) -> bool:
    return c.drivable and resolve_eta(c)[0] is None


def select_route(candidates: Iterable[RouteCandidate],
                 failure_reasons: Optional[Dict[str, str]] = None) -> SelectionResult:
    cands = list(candidates)
    if not cands:
        raise NoValidRouteError("Danh sách tuyến ứng viên rỗng")
    failure_reasons = failure_reasons or {}

    ranked: List[RankedRoute] = []
    excluded: List[Tuple[str, str]] = []
    excluded_ids = set()
    seen = set()

    def _add_excluded(rid: str, reason: str) -> None:
        if rid not in excluded_ids:
            excluded_ids.add(rid)
            excluded.append((rid, reason))

    for c in cands:
        if not c.drivable:
            _add_excluded(c.route_id, "đường không đi được")
            continue
        if c.route_id in seen:
            _add_excluded(c.route_id, "route_id trùng lặp")
            continue
        seen.add(c.route_id)
        eta, src = resolve_eta(c)
        if eta is None:
            reason = "thiếu ETA (cả ML lẫn OSRM)"
            if c.route_id in failure_reasons:
                reason += f"; {failure_reasons[c.route_id]}"
            _add_excluded(c.route_id, reason)
            continue
        dist = float(c.distance_m) if _valid_number(c.distance_m) else None
        ranked.append(RankedRoute(c.route_id, eta, src, dist))

    if not ranked:
        reasons = "; ".join(f"{rid}: {why}" for rid, why in excluded)
        raise NoValidRouteError(f"Không có tuyến hợp lệ ({reasons})")

    def _cmp_ranked(a: RankedRoute, b: RankedRoute) -> int:
        if not math.isclose(a.eta_s, b.eta_s, rel_tol=0.0, abs_tol=_TIE_TOL):
            return -1 if a.eta_s < b.eta_s else 1
        da = a.distance_m if a.distance_m is not None else math.inf
        db = b.distance_m if b.distance_m is not None else math.inf
        if da != db:
            return -1 if da < db else 1
        if a.route_id != b.route_id:
            return -1 if a.route_id < b.route_id else 1
        return 0

    ranked.sort(key=cmp_to_key(_cmp_ranked))
    best = ranked[0]
    tie = any(math.isclose(r.eta_s, best.eta_s, rel_tol=0.0, abs_tol=_TIE_TOL) for r in ranked[1:])

    warnings: List[str] = []
    if len({r.source for r in ranked}) > 1:
        warnings.append("Các tuyến dùng ETA từ nguồn khác nhau (ML và OSRM); "
                        "ETA OSRM không tính tắc đường nên có thể thấp hơn thực tế.")
    if best.source == SOURCE_OSRM:
        warnings.append(f"Tuyến {best.route_id} được chọn bằng ETA fallback OSRM.")
    if tie:
        warnings.append("ETA bằng nhau, đã phân định theo khoảng cách ngắn hơn rồi route_id.")

    return SelectionResult(best=best, ranking=ranked, excluded=excluded,
                           tie_broken=tie, warnings=warnings)


def fill_osrm_fallback(candidates: Iterable[RouteCandidate],
                       osrm: Any) -> Tuple[List[RouteCandidate], Dict[str, str]]:
    """Gọi osrm.route(origin, destination) cho đúng các tuyến thiếu ETA.

    Trả về (danh sách tuyến đã điền eta_osrm, {route_id: lý do lỗi OSRM}).
    """
    filled: List[RouteCandidate] = []
    failures: Dict[str, str] = {}
    called = set()
    cache: Dict[Tuple[Coord, Coord], Any] = {}
    for c in candidates:
        if (not needs_osrm_fallback(c) or c.origin is None or c.destination is None
                or c.route_id in called):
            filled.append(c)
            continue
        called.add(c.route_id)
        origin_key = tuple(c.origin)
        dest_key = tuple(c.destination)
        cache_key = (origin_key, dest_key)

        if cache_key in cache:
            cached = cache[cache_key]
            if isinstance(cached, Exception):
                failures[c.route_id] = f"OSRM lỗi: {cached}"
                filled.append(c)
            else:
                dur_s, dist_m = cached
                distance = c.distance_m if _valid_number(c.distance_m) else dist_m
                filled.append(replace(c, eta_osrm=dur_s, distance_m=distance))
            continue

        try:
            result = osrm.route(origin_key, dest_key)
        except OsrmError as exc:
            failures[c.route_id] = f"OSRM lỗi: {exc}"
            cache[cache_key] = exc
            filled.append(c)
            continue
        if hasattr(result, "duration_s"):
            dur_s = float(result.duration_s)
            dist_m = getattr(result, "distance_m", None)
        else:
            dur_s = float(result)
            dist_m = None
        cache[cache_key] = (dur_s, dist_m)
        distance = c.distance_m if _valid_number(c.distance_m) else dist_m
        filled.append(replace(c, eta_osrm=dur_s, distance_m=distance))
    return filled, failures


def select_route_with_fallback(candidates: Iterable[RouteCandidate],
                               osrm: Any = None) -> SelectionResult:
    cands = list(candidates)
    if osrm is None:
        return select_route(cands)
    filled, failures = fill_osrm_fallback(cands, osrm)
    result = select_route(filled, failure_reasons=failures)
    if failures:
        result.warnings.append("Gọi OSRM thất bại cho: " + ", ".join(sorted(failures))
                               + "; các tuyến này bị loại.")
    return result


if __name__ == "__main__":
    demo = [
        RouteCandidate("R1", eta_ml=1500, eta_osrm=1200, distance_m=9000),
        RouteCandidate("R2", eta_ml=None, eta_osrm=1400, distance_m=8000),
        RouteCandidate("R3", eta_ml=1300, distance_m=11000),
        RouteCandidate("R4", eta_ml=900, drivable=False),
    ]
    res = select_route(demo)
    print("Tuyến được chọn:", res.best)
    for r in res.ranking:
        print("  ", r)
    print("Bị loại:", res.excluded)
    print("Cảnh báo:", res.warnings)
