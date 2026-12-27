"""Fleet management (audit 12/2026, P1): quản lý xe thật và gán xe cho shipper.

Khác với shippers.vehicle_id (mã xe tự khai khi đăng ký, không kiểm soát được), bảng vehicles
là nguồn dữ liệu xe nhân viên tự nhập: biển số, loại xe, tải trọng, tình trạng. Một xe được gán
cho tối đa 1 shipper tại một thời điểm (assigned_shipper_id UNIQUE); muốn đổi xe cho shipper
khác phải unassign trước.
"""

from typing import Any, Dict, List, Optional

from ..core.db import ExtDB, now_iso
from ..core.errors import ExtError


def _row_or_404(db: ExtDB, vehicle_id: int) -> Dict[str, Any]:
    row = db.one("SELECT * FROM vehicles WHERE vehicle_id = ?", (vehicle_id,))
    if not row:
        raise ExtError(404, "Không tìm thấy xe")
    return row


def create_vehicle(db: ExtDB, *, plate_number: str, vehicle_type: str,
                   capacity_kg: Optional[float] = None, note: Optional[str] = None) -> Dict[str, Any]:
    plate_number = plate_number.strip().upper()
    if not plate_number:
        raise ExtError(422, "Biển số không được để trống")
    with db.tx():
        if db.one("SELECT 1 FROM vehicles WHERE plate_number = ?", (plate_number,)):
            raise ExtError(409, "Biển số đã tồn tại trong hệ thống")
        vid = db.execute(
            "INSERT INTO vehicles(plate_number, vehicle_type, capacity_kg, note, created_at) VALUES (?,?,?,?,?)",
            (plate_number, vehicle_type, capacity_kg, note, now_iso()),
        ).lastrowid
    return _row_or_404(db, vid)


def list_vehicles(db: ExtDB, status: Optional[str] = None) -> List[Dict[str, Any]]:
    if status:
        return db.all("SELECT * FROM vehicles WHERE status = ? ORDER BY vehicle_id", (status,))
    return db.all("SELECT * FROM vehicles ORDER BY vehicle_id")


def get_vehicle(db: ExtDB, vehicle_id: int) -> Dict[str, Any]:
    return _row_or_404(db, vehicle_id)


def update_vehicle(db: ExtDB, vehicle_id: int, *, plate_number: Optional[str] = None,
                   vehicle_type: Optional[str] = None, capacity_kg: Optional[float] = None,
                   status: Optional[str] = None, note: Optional[str] = None) -> Dict[str, Any]:
    _row_or_404(db, vehicle_id)
    if plate_number is not None:
        plate_number = plate_number.strip().upper()
        if not plate_number:
            raise ExtError(422, "Biển số không được để trống")
    with db.tx():
        if plate_number is not None and db.one(
                "SELECT 1 FROM vehicles WHERE plate_number = ? AND vehicle_id != ?", (plate_number, vehicle_id)):
            raise ExtError(409, "Biển số đã tồn tại trong hệ thống")
        db.execute(
            "UPDATE vehicles SET plate_number = COALESCE(?, plate_number), "
            "vehicle_type = COALESCE(?, vehicle_type), capacity_kg = COALESCE(?, capacity_kg), "
            "status = COALESCE(?, status), note = COALESCE(?, note) WHERE vehicle_id = ?",
            (plate_number, vehicle_type, capacity_kg, status, note, vehicle_id),
        )
    return _row_or_404(db, vehicle_id)


def delete_vehicle(db: ExtDB, vehicle_id: int) -> None:
    row = _row_or_404(db, vehicle_id)
    if row["assigned_shipper_id"] is not None:
        raise ExtError(409, "Xe đang được gán cho một shipper, hãy gỡ gán trước khi xoá")
    with db.tx():
        db.execute("DELETE FROM vehicles WHERE vehicle_id = ?", (vehicle_id,))


def assign_vehicle(db: ExtDB, vehicle_id: int, shipper_id: int) -> Dict[str, Any]:
    vehicle = _row_or_404(db, vehicle_id)
    if vehicle["status"] != "ACTIVE":
        raise ExtError(409, "Chỉ gán được xe đang ở trạng thái hoạt động (ACTIVE)")
    if vehicle["assigned_shipper_id"] == shipper_id:
        return vehicle
    if vehicle["assigned_shipper_id"] is not None:
        raise ExtError(409, "Xe này đang được gán cho shipper khác, hãy gỡ gán trước")
    with db.tx():
        if not db.one("SELECT 1 FROM shippers WHERE shipper_id = ?", (shipper_id,)):
            raise ExtError(404, "Không tìm thấy shipper")
        if db.one("SELECT 1 FROM vehicles WHERE assigned_shipper_id = ?", (shipper_id,)):
            raise ExtError(409, "Shipper này đã có xe khác, hãy gỡ gán xe cũ trước")
        db.execute("UPDATE vehicles SET assigned_shipper_id = ? WHERE vehicle_id = ?", (shipper_id, vehicle_id))
    return _row_or_404(db, vehicle_id)


def unassign_vehicle(db: ExtDB, vehicle_id: int) -> Dict[str, Any]:
    _row_or_404(db, vehicle_id)
    with db.tx():
        db.execute("UPDATE vehicles SET assigned_shipper_id = NULL WHERE vehicle_id = ?", (vehicle_id,))
    return _row_or_404(db, vehicle_id)
