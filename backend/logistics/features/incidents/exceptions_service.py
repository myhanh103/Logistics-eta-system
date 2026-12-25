from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError
from logistics.features.audit_log import audit_service as audit
from logistics.features.dispatch import instant_service, rescue_service
from logistics.features.delivery_routes.routes_service import cancel_route_in_tx, get_route
from logistics.features.notifications.notifications import notify, notify_staff
from logistics.core.rows import row_or_404

logger = logging.getLogger("logistics")

CATEGORIES = (
    "VEHICLE_BREAKDOWN", "GPS_LOST", "WRONG_ADDRESS", "CUSTOMER_UNAVAILABLE",
    "CAPACITY_VIOLATION", "MISSED_WINDOW", "OTHER",
)

_LABELS = {
    "VEHICLE_BREAKDOWN": "Xe hỏng",
    "GPS_LOST": "Mất tín hiệu GPS",
    "WRONG_ADDRESS": "Sai địa chỉ giao",
    "CUSTOMER_UNAVAILABLE": "Khách không có nhà",
    "CAPACITY_VIOLATION": "Vượt tải trọng",
    "MISSED_WINDOW": "Lỡ khung giờ giao",
    "OTHER": "Khác",
}


def _row_or_404(db: ExtDB, exception_id: int) -> Dict[str, Any]:
    return row_or_404(db, "exceptions", "exception_id", exception_id, "Không tìm thấy sự cố")


def report_exception(db: ExtDB, user: Dict[str, Any], route_id: int, *, category: str,
                     order_id: Optional[int] = None, note: Optional[str] = None) -> Dict[str, Any]:
    if category not in CATEGORIES:
        raise ExtError(422, f"Loại sự cố không hợp lệ: {category}")
    route = get_route(db, route_id, with_live=False)
    if user["role"] == "shipper" and route["shipper_user_id"] != user["user_id"]:
        raise ExtError(403, "Tuyến này không thuộc về bạn")
    if route["status"] not in ("PLANNED", "IN_PROGRESS"):
        raise ExtError(409, "Tuyến đã kết thúc hoặc đã huỷ, không thể báo sự cố")
    if order_id is not None and not any(s["order_id"] == order_id for s in route["stops"]):
        raise ExtError(404, "Đơn này không thuộc tuyến")

    label = _LABELS[category]
    with db.tx():
        dup = category != "OTHER" and db.one(
            "SELECT exception_id FROM exceptions WHERE route_id = ? AND category = ? AND status = 'OPEN' "
            "AND COALESCE(order_id, -1) = COALESCE(?, -1)", (route_id, category, order_id))
        if dup:
            raise ExtError(409, f"Sự cố '{label}' của tuyến #{route_id} đang mở (#{dup['exception_id']}), chưa được xử lý")
        exception_id = db.execute(
            "INSERT INTO exceptions(route_id, order_id, category, note, created_by, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (route_id, order_id, category, note, user["user_id"], now_iso()),
        ).lastrowid
        text = f"Tuyến #{route_id}: {label}" + (f" — {note}" if note else "")
        notify_staff(db, "EXCEPTION_REPORTED", f"Sự cố: {label}", text, order_id)
        audit.record(db, user["user_id"], "EXCEPTION_REPORTED", "exception", exception_id,
                    f"Tuyến #{route_id}: {label}")

        if category == "VEHICLE_BREAKDOWN":
            vehicle = db.one("SELECT vehicle_id FROM vehicles WHERE status = 'ACTIVE' AND assigned_shipper_id = ?",
                             (route["shipper_id"],))
            if vehicle:
                db.execute("UPDATE vehicles SET status = 'MAINTENANCE' WHERE vehicle_id = ?", (vehicle["vehicle_id"],))
                db.execute("UPDATE exceptions SET maintenance_vehicle_id = ? WHERE exception_id = ?",
                           (vehicle["vehicle_id"], exception_id))
            instant_service.give_back_unpicked(db, route_id, user["user_id"], "xe hỏng khi chưa lấy hàng")
            for later in db.all("SELECT route_id FROM routes WHERE shipper_id = ? AND status = 'PLANNED'",
                                (route["shipper_id"],)):
                cancel_route_in_tx(db, later["route_id"], user["user_id"], f"Xe hỏng ở tuyến #{route_id}")

    if category == "VEHICLE_BREAKDOWN" and get_route(db, route_id, with_live=False)["status"] == "IN_PROGRESS":
        try:
            plan = rescue_service.propose(db, user["user_id"], route_id)
            notify_staff(db, "RESCUE_PROPOSED", "Có phương án cứu đơn",
                         f"Tuyến #{route_id}: {plan['chosen']['shipper_name']} nhận {plan['summary']['orders']} đơn. Vào Điều phối để duyệt.")
        except ExtError as exc:
            notify_staff(db, "RESCUE_PROPOSED", "Chưa có phương án cứu đơn", f"Tuyến #{route_id}: {exc.detail}")
        except Exception:
            logger.exception("Tính phương án cứu đơn thất bại (tuyến %s)", route_id)

    return _row_or_404(db, exception_id)


def resolve_exception(db: ExtDB, user: Dict[str, Any], exception_id: int) -> Dict[str, Any]:
    with db.tx():
        row = _row_or_404(db, exception_id)
        if row["status"] != "OPEN":
            raise ExtError(409, "Sự cố đã được xử lý")
        db.execute("UPDATE exceptions SET status = 'RESOLVED', resolved_at = ?, resolved_by = ? "
                  "WHERE exception_id = ?", (now_iso(), user["user_id"], exception_id))
        audit.record(db, user["user_id"], "EXCEPTION_RESOLVED", "exception", exception_id)
        notify(db, get_route(db, row["route_id"], with_live=False)["shipper_user_id"], "EXCEPTION_RESOLVED", "Sự cố đã được xử lý",
               f"Tuyến #{row['route_id']}: {_LABELS[row['category']]}.")
        vid = row["maintenance_vehicle_id"]
        if vid and db.execute("UPDATE vehicles SET status = 'ACTIVE' WHERE vehicle_id = ? AND status = 'MAINTENANCE'",
                              (vid,)).rowcount:
            audit.record(db, user["user_id"], "VEHICLE_RESTORED", "vehicle", vid, f"Xử lý sự cố #{exception_id}")
    return _row_or_404(db, exception_id)


def list_exceptions(db: ExtDB, user: Dict[str, Any], route_id: Optional[int] = None,
                    status: Optional[str] = None) -> List[Dict[str, Any]]:
    clauses, params = [], []
    if route_id is not None:
        clauses.append("e.route_id = ?")
        params.append(route_id)
    if status is not None:
        clauses.append("e.status = ?")
        params.append(status)
    if user["role"] == "shipper":
        clauses.append("r.shipper_id = (SELECT shipper_id FROM shippers WHERE user_id = ?)")
        params.append(user["user_id"])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return db.all(
        f"SELECT e.* FROM exceptions e JOIN routes r ON r.route_id = e.route_id {where} "
        "ORDER BY e.exception_id DESC", tuple(params))
