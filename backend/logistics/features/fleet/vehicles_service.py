from typing import Any, Dict, List, Optional

from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError
from logistics.features.audit_log import audit_service as audit
from logistics.features.notifications.notifications import notify_staff
from logistics.core.rows import row_or_404


def _row_or_404(db: ExtDB, vehicle_id: int) -> Dict[str, Any]:
    return row_or_404(db, "vehicles", "vehicle_id", vehicle_id, "Không tìm thấy xe")


def create_vehicle(db: ExtDB, *, plate_number: str, vehicle_type: str,
                   capacity_kg: Optional[float] = None, note: Optional[str] = None,
                   actor: Optional[int] = None) -> Dict[str, Any]:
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
        audit.record(db, actor, "VEHICLE_CREATED", "vehicle", vid, f"{plate_number} ({vehicle_type})")
    return _row_or_404(db, vid)


def list_vehicles(db: ExtDB, status: Optional[str] = None) -> List[Dict[str, Any]]:
    if status:
        return db.all("SELECT * FROM vehicles WHERE status = ? ORDER BY vehicle_id", (status,))
    return db.all("SELECT * FROM vehicles ORDER BY vehicle_id")


def get_vehicle(db: ExtDB, vehicle_id: int) -> Dict[str, Any]:
    return _row_or_404(db, vehicle_id)


def update_vehicle(db: ExtDB, vehicle_id: int, *, plate_number: Optional[str] = None,
                   vehicle_type: Optional[str] = None, capacity_kg: Optional[float] = None,
                   status: Optional[str] = None, note: Optional[str] = None, actor: Optional[int] = None) -> Dict[str, Any]:
    row = _row_or_404(db, vehicle_id)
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
        audit.record(db, actor, "VEHICLE_UPDATED", "vehicle", vehicle_id, f"{row['plate_number']}: " + audit.changes(
            plate_number=plate_number, vehicle_type=vehicle_type, capacity_kg=capacity_kg, status=status, note=note))
    return _row_or_404(db, vehicle_id)


def delete_vehicle(db: ExtDB, vehicle_id: int, actor: Optional[int] = None) -> None:
    row = _row_or_404(db, vehicle_id)
    if row["assigned_shipper_id"] is not None:
        raise ExtError(409, "Xe đang được gán cho một shipper, hãy gỡ gán trước khi xoá")
    with db.tx():
        db.execute("UPDATE exceptions SET maintenance_vehicle_id = NULL WHERE maintenance_vehicle_id = ?", (vehicle_id,))
        db.execute("DELETE FROM vehicles WHERE vehicle_id = ?", (vehicle_id,))
        audit.record(db, actor, "VEHICLE_DELETED", "vehicle", vehicle_id, row["plate_number"])


def assign_vehicle(db: ExtDB, vehicle_id: int, shipper_id: int, actor: Optional[int] = None) -> Dict[str, Any]:
    with db.tx():
        vehicle = _row_or_404(db, vehicle_id)
        if vehicle["status"] != "ACTIVE":
            raise ExtError(409, "Chỉ gán được xe đang ở trạng thái hoạt động (ACTIVE)")
        if vehicle["assigned_shipper_id"] == shipper_id:
            return vehicle
        if vehicle["assigned_shipper_id"] is not None:
            raise ExtError(409, "Xe này đang được gán cho shipper khác, hãy gỡ gán trước")
        shipper = db.one("SELECT u.full_name FROM shippers s JOIN users u ON u.user_id = s.user_id WHERE s.shipper_id = ?", (shipper_id,))
        if not shipper:
            raise ExtError(404, "Không tìm thấy shipper")
        if db.one("SELECT 1 FROM vehicles WHERE assigned_shipper_id = ?", (shipper_id,)):
            raise ExtError(409, "Shipper này đã có xe khác, hãy gỡ gán xe cũ trước")
        db.execute("UPDATE vehicles SET assigned_shipper_id = ? WHERE vehicle_id = ?", (shipper_id, vehicle_id))
        audit.record(db, actor, "VEHICLE_ASSIGNED", "vehicle", vehicle_id, f"{vehicle['plate_number']} cho {shipper['full_name']}")
    return _row_or_404(db, vehicle_id)


def set_vehicle_depot(db: ExtDB, vehicle_id: int, depot_id: Optional[int], actor: Optional[int] = None) -> Dict[str, Any]:
    row, place = _row_or_404(db, vehicle_id), "kho nào cũng được"
    if depot_id is not None:
        place = row_or_404(db, "depots", "depot_id", depot_id, "Không tìm thấy kho")["name"]
    with db.tx():
        db.execute("UPDATE vehicles SET depot_id = ? WHERE vehicle_id = ?", (depot_id, vehicle_id))
        audit.record(db, actor, "VEHICLE_DEPOT_SET", "vehicle", vehicle_id, f"{row['plate_number']}: {place}")
    return _row_or_404(db, vehicle_id)


def unassign_vehicle(db: ExtDB, vehicle_id: int, actor: Optional[int] = None) -> Dict[str, Any]:
    row = _row_or_404(db, vehicle_id)
    with db.tx():
        db.execute("UPDATE vehicles SET assigned_shipper_id = NULL WHERE vehicle_id = ?", (vehicle_id,))
        audit.record(db, actor, "VEHICLE_UNASSIGNED", "vehicle", vehicle_id, row["plate_number"])
    return _row_or_404(db, vehicle_id)


def declare_own_vehicle(db: ExtDB, user_id: int, *, plate_number: str, vehicle_type: str, capacity_kg: float) -> Dict[str, Any]:
    who = db.one("SELECT s.shipper_id, u.full_name FROM shippers s JOIN users u ON u.user_id = s.user_id WHERE s.user_id = ?", (user_id,))
    if not who:
        raise ExtError(404, "Không tìm thấy hồ sơ shipper")
    if db.one("SELECT 1 FROM vehicles WHERE assigned_shipper_id = ?", (who["shipper_id"],)):
        raise ExtError(409, "Bạn đã có xe. Cần đổi xe thì báo quản lý")
    if db.one("SELECT 1 FROM vehicles WHERE plate_number = ?", (plate_number.strip().upper(),)):
        raise ExtError(409, "Biển số này đã có trong hệ thống. Hãy nhờ quản lý gán xe cho bạn")
    vehicle = create_vehicle(db, plate_number=plate_number, vehicle_type=vehicle_type, capacity_kg=capacity_kg,
                             note="Shipper tự khai", actor=user_id)
    vehicle = assign_vehicle(db, vehicle["vehicle_id"], who["shipper_id"], user_id)
    with db.tx():
        notify_staff(db, "VEHICLE_DECLARED", "Shipper khai xe",
                     f"{who['full_name']} khai xe {vehicle['plate_number']}, chở tối đa {capacity_kg:g} kg và đã nhận đơn được.")
    return vehicle
