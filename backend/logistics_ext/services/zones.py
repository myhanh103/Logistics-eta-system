"""Khu vực cấm/giới hạn theo loại xe — "chọn tuyến theo biển báo" (audit 12/2026).

Hệ thống không build lại OSRM với profile riêng cho xe tải (cần Docker + dữ liệu bản đồ vài
trăm MB, không kiểm thử được trong môi trường phát triển/CI hiện tại — xem README). Thay vào đó
nhân viên tự khai các khu vực có biển cấm tải/giới hạn loại xe thực tế (vd. khu trung tâm cấm xe
tải giờ cao điểm); hệ thống chặn tạo tuyến nếu điểm giao nằm trong khu vực mà loại xe của shipper
không được phép vào. Dùng khoảng cách Haversine (calculate_haversine_distance, app/services/
route_selector.py — code gốc, chỉ GỌI không sửa) tới tâm vùng, không cần gọi OSRM.
"""

from typing import Any, Dict, List, Optional, Tuple

from app.services.route_selector import calculate_haversine_distance

from ..core.db import ExtDB, now_iso
from ..core.errors import ExtError

VEHICLE_TYPES = ("MOTORBIKE", "VAN", "TRUCK")


def _parse_vehicle_types(value: Any) -> List[str]:
    if isinstance(value, str):
        value = [value]
    types = sorted({str(v).strip().upper() for v in value if str(v).strip()})
    if not types:
        raise ExtError(422, "Cần chọn ít nhất một loại xe bị áp dụng")
    bad = [t for t in types if t not in VEHICLE_TYPES]
    if bad:
        raise ExtError(422, f"Loại xe không hợp lệ: {', '.join(bad)}")
    return types


def _row_or_404(db: ExtDB, zone_id: int) -> Dict[str, Any]:
    row = db.one("SELECT * FROM restricted_zones WHERE zone_id = ?", (zone_id,))
    if not row:
        raise ExtError(404, "Không tìm thấy khu vực")
    row["vehicle_types"] = row["vehicle_types"].split(",")
    return row


def create_zone(db: ExtDB, *, name: str, vehicle_types: List[str], center_lat: float,
                center_lng: float, radius_m: float, note: Optional[str] = None) -> Dict[str, Any]:
    name = name.strip()
    if not name:
        raise ExtError(422, "Tên khu vực không được để trống")
    types = _parse_vehicle_types(vehicle_types)
    zid = db.execute(
        "INSERT INTO restricted_zones(name, vehicle_types, center_lat, center_lng, radius_m, note, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (name, ",".join(types), center_lat, center_lng, radius_m, note, now_iso()),
    ).lastrowid
    return _row_or_404(db, zid)


def list_zones(db: ExtDB) -> List[Dict[str, Any]]:
    rows = db.all("SELECT * FROM restricted_zones ORDER BY zone_id")
    for r in rows:
        r["vehicle_types"] = r["vehicle_types"].split(",")
    return rows


def get_zone(db: ExtDB, zone_id: int) -> Dict[str, Any]:
    return _row_or_404(db, zone_id)


def update_zone(db: ExtDB, zone_id: int, *, name: Optional[str] = None,
                vehicle_types: Optional[List[str]] = None, center_lat: Optional[float] = None,
                center_lng: Optional[float] = None, radius_m: Optional[float] = None,
                note: Optional[str] = None) -> Dict[str, Any]:
    _row_or_404(db, zone_id)
    if name is not None:
        name = name.strip()
        if not name:
            raise ExtError(422, "Tên khu vực không được để trống")
    types_csv = ",".join(_parse_vehicle_types(vehicle_types)) if vehicle_types is not None else None
    db.execute(
        "UPDATE restricted_zones SET name = COALESCE(?, name), vehicle_types = COALESCE(?, vehicle_types), "
        "center_lat = COALESCE(?, center_lat), center_lng = COALESCE(?, center_lng), "
        "radius_m = COALESCE(?, radius_m), note = COALESCE(?, note) WHERE zone_id = ?",
        (name, types_csv, center_lat, center_lng, radius_m, note, zone_id),
    )
    return _row_or_404(db, zone_id)


def delete_zone(db: ExtDB, zone_id: int) -> None:
    _row_or_404(db, zone_id)
    db.execute("DELETE FROM restricted_zones WHERE zone_id = ?", (zone_id,))


def find_violations(db: ExtDB, vehicle_type: Optional[str],
                    points: List[Tuple[str, float, float]]) -> List[Dict[str, Any]]:
    """points: [(nhãn điểm vd. order_code, lat, lng), ...]. Trả về danh sách vi phạm (rỗng nếu
    không có xe/loại xe không nằm trong vùng cấm nào)."""
    if not vehicle_type:
        return []
    violations = []
    for zone in list_zones(db):
        if vehicle_type not in zone["vehicle_types"]:
            continue
        for label, lat, lng in points:
            dist_m = calculate_haversine_distance((zone["center_lat"], zone["center_lng"]), (lat, lng)) * 1000
            if dist_m <= zone["radius_m"]:
                violations.append({"zone": zone["name"], "zone_id": zone["zone_id"], "point": label,
                                   "distance_m": round(dist_m, 1)})
    return violations
