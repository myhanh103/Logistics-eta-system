from typing import Any, Dict, List, Optional

from logistics.core.db import ExtDB
from logistics.core.errors import ExtError
from logistics.features.accounts.service import public_user, write_active
from logistics.features.audit_log import audit_service as audit
from logistics.features.delivery_routes.routes_service import cancel_route_in_tx


def list_pending_shippers(db: ExtDB) -> list[Dict[str, Any]]:
    rows = db.all(
        "SELECT u.user_id FROM users u JOIN roles r ON r.role_id = u.role_id "
        "WHERE r.role_name = 'shipper' AND u.pending_approval = 1 ORDER BY u.created_at",
    )
    return [public_user(db, r["user_id"]) for r in rows]


def _pending_shipper_or_404(db: ExtDB, shipper_id: int) -> Dict[str, Any]:
    row = db.one(
        "SELECT u.user_id FROM users u JOIN shippers s ON s.user_id = u.user_id "
        "JOIN roles r ON r.role_id = u.role_id WHERE s.shipper_id = ? AND r.role_name = 'shipper' AND u.pending_approval = 1",
        (shipper_id,),
    )
    if not row:
        raise ExtError(404, "Không có shipper đang chờ duyệt với mã này")
    return row


def approve_shipper(db: ExtDB, shipper_id: int, actor: Optional[int] = None) -> Dict[str, Any]:
    with db.tx():
        row = _pending_shipper_or_404(db, shipper_id)
        write_active(db, actor, public_user(db, row["user_id"]), True)
    return public_user(db, row["user_id"])


def _active_shipper_or_404(db: ExtDB, shipper_id: int) -> Dict[str, Any]:
    row = db.one(
        "SELECT u.user_id FROM users u JOIN shippers s ON s.user_id = u.user_id "
        "JOIN roles r ON r.role_id = u.role_id WHERE s.shipper_id = ? AND r.role_name = 'shipper'",
        (shipper_id,),
    )
    if not row:
        raise ExtError(404, "Không tìm thấy shipper")
    return row


def set_shipper_locked(db: ExtDB, shipper_id: int, locked: bool, actor: Optional[int] = None) -> Dict[str, Any]:
    row = _active_shipper_or_404(db, shipper_id)
    with db.tx():
        owner = db.one("SELECT u.locked_by_admin, a.role_id = (SELECT role_id FROM roles WHERE role_name = 'admin') AS by_admin "
                       "FROM users u LEFT JOIN users a ON a.user_id = ? WHERE u.user_id = ?", (actor, row["user_id"]))
        if not locked and owner["locked_by_admin"] and not owner["by_admin"]:
            raise ExtError(403, "Tài khoản do quản trị khoá, chỉ quản trị mở được")
        target = public_user(db, row["user_id"])
        if locked and target["pending_approval"]:
            raise ExtError(409, "Tài khoản đang chờ duyệt: hãy duyệt hoặc từ chối")
        write_active(db, actor, target, not locked)
        if locked:
            for r in db.all("SELECT route_id FROM routes WHERE shipper_id = ? AND status IN ('PLANNED','IN_PROGRESS')",
                            (shipper_id,)):
                cancel_route_in_tx(db, r["route_id"], actor, "Tài khoản shipper bị khóa")
    return public_user(db, row["user_id"])


def update_shipper_profile(db: ExtDB, shipper_id: int, *, full_name=None,
                           phone=None, vehicle_id=None, shift_hours=None, clear_phone: bool = False,
                           actor: Optional[int] = None) -> Dict[str, Any]:
    row = _active_shipper_or_404(db, shipper_id)
    with db.tx():
        if full_name is not None or phone is not None:
            db.execute("UPDATE users SET full_name = COALESCE(?, full_name), phone = COALESCE(?, phone) "
                      "WHERE user_id = ?", (full_name, phone, row["user_id"]))
        if clear_phone:
            db.execute("UPDATE users SET phone = NULL WHERE user_id = ?", (row["user_id"],))
        if shift_hours is not None:
            db.execute("UPDATE shippers SET shift_hours = ? WHERE shipper_id = ?", (shift_hours, shipper_id))
        if vehicle_id is not None:
            if not vehicle_id.strip():
                raise ExtError(422, "Shipper cần có mã xe (vehicle_id)")
            db.execute("UPDATE shippers SET vehicle_id = ? WHERE shipper_id = ?", (vehicle_id.strip(), shipper_id))
        audit.record(db, actor, "SHIPPER_UPDATED", "user", row["user_id"], f"{public_user(db, row['user_id'])['username']}: " + audit.changes(
            full_name=full_name, phone="đã xoá" if clear_phone else phone, vehicle_id=vehicle_id, shift_hours=shift_hours))
    return public_user(db, row["user_id"])


def shipper_workload(db: ExtDB, shipper_id: int) -> Dict[str, Any]:
    _active_shipper_or_404(db, shipper_id)
    current = db.one(
        "SELECT route_id, status, started_at FROM routes WHERE shipper_id = ? AND status = 'IN_PROGRESS'",
        (shipper_id,),
    )
    counts = db.all("SELECT status, COUNT(*) AS n FROM routes WHERE shipper_id = ? GROUP BY status", (shipper_id,))
    return {
        "shipper_id": shipper_id,
        "current_route": current,
        "route_counts": {c["status"]: c["n"] for c in counts},
    }


def reject_shipper(db: ExtDB, shipper_id: int, actor: Optional[int] = None) -> None:
    with db.tx():
        row = _pending_shipper_or_404(db, shipper_id)
        audit.record(db, actor, "SHIPPER_REJECTED", "user", row["user_id"], public_user(db, row["user_id"])["username"])
        db.execute("UPDATE vehicles SET assigned_shipper_id = NULL WHERE assigned_shipper_id = ?", (shipper_id,))
        db.execute("DELETE FROM shippers WHERE user_id = ?", (row["user_id"],))
        db.execute("DELETE FROM users WHERE user_id = ?", (row["user_id"],))


def list_shippers(db: ExtDB, include_locked: bool = False) -> List[Dict[str, Any]]:
    where = "" if include_locked else "WHERE u.is_active = 1"
    return db.all(
        f"SELECT s.shipper_id, s.vehicle_id, s.status, s.shift_hours, s.accepting, u.full_name, u.phone, u.is_active, u.pending_approval, "
        f"v.plate_number AS fleet_plate, v.status AS fleet_vehicle_status FROM shippers s "
        f"JOIN users u ON u.user_id = s.user_id LEFT JOIN vehicles v ON v.assigned_shipper_id = s.shipper_id "
        f"{where} ORDER BY s.shipper_id")
