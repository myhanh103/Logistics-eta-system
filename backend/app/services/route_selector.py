from functools import cmp_to_key
import math
import numbers
from dataclasses import dataclass, field, replace
from typing import List, Optional, Tuple, Any, Union, Dict

SOURCE_ML = "ML"
SOURCE_OSRM = "OSRM"


class NoValidRouteError(Exception):
    """Lỗi khi không có tuyến đường nào hợp lệ."""
    pass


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


@dataclass
class RouteCandidate:
    route_id: str
    origin: Optional[Tuple[float, float]] = None
    destination: Optional[Tuple[float, float]] = None
    drivable: bool = True
    eta_ml: Optional[Any] = None
    eta_osrm: Optional[float] = None
    distance_m: Optional[float] = None

    @classmethod
    def from_dict(cls, data: dict):
        raw_id = data.get("route_id")
        if raw_id is None or not str(raw_id).strip():
            raise ValueError("route_id không được rỗng hoặc None")
        route_id = str(raw_id).strip()

        def _parse_coord(val):
            if val is None:
                return None
            if isinstance(val, (list, tuple)):
                if len(val) != 2:
                    raise ValueError(f"Tọa độ phải có đúng 2 phần tử, nhận được {len(val)}")
                raw_lat, raw_lon = val[0], val[1]
                if (
                    isinstance(raw_lat, bool)
                    or isinstance(raw_lon, bool)
                    or not isinstance(raw_lat, numbers.Real)
                    or not isinstance(raw_lon, numbers.Real)
                ):
                    raise ValueError(f"Toạ độ phải là cặp số (lat, lon): {val!r}")
                lat, lon = float(raw_lat), float(raw_lon)
                if not (math.isfinite(lat) and math.isfinite(lon)):
                    raise ValueError(f"Toạ độ phải là số hữu hạn: {val!r}")
                if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
                    raise ValueError(f"Toạ độ ngoài phạm vi hợp lệ lat[-90,90], lng[-180,180]: {val!r}")
                return (lat, lon)
            raise ValueError(f"Toạ độ phải là (lat, lon): {val!r}")

        origin = _parse_coord(data.get("origin"))
        destination = _parse_coord(data.get("destination"))
        drivable = _parse_drivable(data.get("drivable", True)) if "drivable" in data else True

        return cls(
            route_id=route_id,
            origin=origin,
            destination=destination,
            drivable=drivable,
            eta_ml=data.get("eta_ml"),
            eta_osrm=data.get("eta_osrm"),
            distance_m=data.get("distance_m")
        )

    @property
    def eta_s(self) -> Optional[float]:
        eta, _ = resolve_eta(self)
        return eta

    @property
    def source(self) -> Optional[str]:
        _, src = resolve_eta(self)
        return src


@dataclass
class SelectionResult:
    best: Optional[RouteCandidate] = None
    ranking: List[str] = field(default_factory=list)
    tie_broken: bool = False
    warnings: List[str] = field(default_factory=list)
    excluded: List[Tuple[str, str]] = field(default_factory=list)


def calculate_haversine_distance(origin, destination) -> float:
    """Tính khoảng cách Haversine giữa 2 điểm (km)."""
    if hasattr(origin, 'lat'):
        lat1, lon1 = origin.lat, origin.lng
    else:
        lat1, lon1 = origin[0], origin[1]

    if hasattr(destination, 'lat'):
        lat2, lon2 = destination.lat, destination.lng
    else:
        lat2, lon2 = destination[0], destination[1]

    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)

    a = (math.sin(dlat / 2) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon / 2) ** 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return r * c


def _is_valid_eta(val: Any) -> bool:
    if val is None or isinstance(val, bool) or not isinstance(val, numbers.Real):
        return False
    f = float(val)
    return math.isfinite(f) and f > 0


def resolve_eta(candidate: RouteCandidate) -> Tuple[Optional[float], Optional[str]]:
    """Xác định ETA và nguồn dữ liệu hợp lệ (ML -> OSRM)."""
    if not candidate.drivable:
        return None, None

    if _is_valid_eta(candidate.eta_ml):
        return float(candidate.eta_ml), SOURCE_ML

    if _is_valid_eta(candidate.eta_osrm):
        return float(candidate.eta_osrm), SOURCE_OSRM

    return None, None


def needs_osrm_fallback(candidate: Union[RouteCandidate, List[RouteCandidate]]) -> bool:
    if isinstance(candidate, RouteCandidate):
        candidates = [candidate]
    else:
        candidates = list(candidate)

    for c in candidates:
        if not c.drivable:
            continue
        eta, _ = resolve_eta(c)
        if eta is None:
            return True
    return False


def fill_osrm_fallback(candidates: List[RouteCandidate], osrm_client) -> Tuple[List[RouteCandidate], Dict[str, str]]:
    failures: Dict[str, str] = {}
    copied = [replace(c) for c in candidates]
    if osrm_client is None:
        return copied, failures

    cache: Dict[Tuple[Tuple[float, float], Tuple[float, float]], Any] = {}

    for c in copied:
        if not c.drivable:
            continue

        eta, _ = resolve_eta(c)
        if eta is not None:
            continue

        if c.origin is None or c.destination is None:
            continue

        origin_key = tuple(c.origin)
        dest_key = tuple(c.destination)
        cache_key = (origin_key, dest_key)

        if cache_key in cache:
            res_val = cache[cache_key]
            if isinstance(res_val, Exception):
                failures[c.route_id] = str(res_val)
            else:
                dur_s, dist_m = res_val
                c.eta_osrm = dur_s
                if c.distance_m is None and dist_m is not None:
                    c.distance_m = dist_m
            continue

        try:
            res = osrm_client.route(origin_key, dest_key)
            if hasattr(res, 'duration_s'):
                dur_s = float(res.duration_s)
                dist_m = getattr(res, 'distance_m', None)
            else:
                dur_s = float(res)
                dist_m = None
            c.eta_osrm = dur_s
            if c.distance_m is None and dist_m is not None:
                c.distance_m = dist_m
            cache[cache_key] = (dur_s, dist_m)
        except Exception as e:
            failures[c.route_id] = str(e)
            cache[cache_key] = e

    return copied, failures


def select_route(
    candidates: List[RouteCandidate],
    failure_reasons: Optional[Dict[str, str]] = None,
) -> SelectionResult:
    if not candidates:
        raise NoValidRouteError("Danh sách tuyến đường rỗng.")

    failure_reasons = failure_reasons or {}
    excluded: List[Tuple[str, str]] = []
    excluded_ids = set()
    seen_ids = set()
    valid_candidates = []

    def _add_excluded(rid: str, reason: str) -> None:
        if rid not in excluded_ids:
            excluded_ids.add(rid)
            excluded.append((rid, reason))

    for c in candidates:
        # 1. Lọc tuyến không đi được trước khi kiểm tra trùng route_id
        if not c.drivable:
            _add_excluded(c.route_id, "không đi được")
            continue

        # 2. Lọc route_id trùng
        if c.route_id in seen_ids:
            _add_excluded(c.route_id, "route_id trùng lặp")
            continue
        seen_ids.add(c.route_id)

        # 3. Lọc tuyến thiếu ETA
        eta, _ = resolve_eta(c)
        if eta is None:
            reason = f"OSRM lỗi: {failure_reasons[c.route_id]}" if c.route_id in failure_reasons else "thiếu ETA"
            _add_excluded(c.route_id, reason)
            continue

        valid_candidates.append(c)

    if not valid_candidates:
        if failure_reasons:
            first_err = next(iter(failure_reasons.values()))
            raise NoValidRouteError(f"OSRM lỗi: {first_err}")
        raise NoValidRouteError("Không có tuyến đường nào hợp lệ.")

    # Kiểm tra nguồn dữ liệu để tạo cảnh báo (warnings)
    sources = {resolve_eta(c)[1] for c in valid_candidates}
    warnings: List[str] = []
    if SOURCE_OSRM in sources:
        warnings.append("Có tuyến đường dùng fallback")
    if len(sources) > 1:
        warnings.append("Các tuyến đường có nguồn khác nhau")

    # Sắp xếp tuyến đường:
    # 1. ETA thấp nhất
    # 2. Khoảng cách ngắn nhất (m) -> nếu thiếu xem như vô cùng lớn
    # 3. Alphabetical theo route_id
    def _cmp_cand(a: RouteCandidate, b: RouteCandidate) -> int:
        ea, _ = resolve_eta(a)
        eb, _ = resolve_eta(b)
        if not math.isclose(ea, eb, rel_tol=0.0, abs_tol=1e-6):
            return -1 if ea < eb else 1
        da = a.distance_m if a.distance_m is not None else float("inf")
        db = b.distance_m if b.distance_m is not None else float("inf")
        if da != db:
            return -1 if da < db else 1
        if a.route_id != b.route_id:
            return -1 if a.route_id < b.route_id else 1
        return 0

    sorted_candidates = sorted(valid_candidates, key=cmp_to_key(_cmp_cand))
    best = sorted_candidates[0]

    # Kiểm tra xem có hòa ETA giữa các tuyến top không
    best_eta, _ = resolve_eta(best)
    tie_broken = False
    if len(sorted_candidates) > 1:
        second_eta, _ = resolve_eta(sorted_candidates[1])
        if math.isclose(best_eta, second_eta, rel_tol=0.0, abs_tol=1e-6):
            tie_broken = True

    ranking = sorted_candidates

    return SelectionResult(
        best=best,
        ranking=ranking,
        tie_broken=tie_broken,
        warnings=warnings,
        excluded=excluded
    )


def select_route_with_fallback(candidates: List[RouteCandidate], osrm_client=None) -> SelectionResult:
    if not candidates:
        raise NoValidRouteError("Danh sách tuyến đường rỗng.")

    working = [replace(c) for c in candidates]
    osrm_failures: Dict[str, str] = {}
    if osrm_client is not None and needs_osrm_fallback(working):
        working, osrm_failures = fill_osrm_fallback(working, osrm_client)

    res = select_route(working, failure_reasons=osrm_failures)

    if osrm_failures and "Gọi OSRM thất bại" not in res.warnings:
        res.warnings.append("Gọi OSRM thất bại")

    return res