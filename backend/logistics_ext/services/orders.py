"""Đơn hàng: tạo, xem theo quyền, sửa, xác nhận, hủy."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ..adapters import legacy_eta as legacy
from ..core.db import ExtDB, now_iso
from ..core.errors import ExtError
from .lifecycle import ORDER_LABELS, set_order_status
from .notifications import notify, order_customer_user, order_code


def validate_deadline(deadline: Optional[str]) -> Optional[str]:
    if not deadline:
        return None
    try:
        dt = legacy.parse_timestamp(deadline)
    except ValueError:
        raise ExtError(422, "deadline phải theo định dạng ISO 8601, vd. 2026-12-14T18:00:00+07:00")
    if dt <= datetime.now(timezone.utc):
        raise ExtError(422, "deadline phải ở tương lai")
    return deadline


def create_order(db: ExtDB, customer_user_id: int, *, items: List[Dict[str, Any]], delivery_address: Optional[str],
                 lat: Optional[float], lng: Optional[float], deadline: Optional[str], service_s: float,
                 note: Optional[str]) -> Dict[str, Any]:
    deadline = validate_deadline(deadline)
    with db.tx():
        cust = db.one("SELECT customer_id, address, lat, lng FROM customers WHERE user_id = ?", (customer_user_id,))
        if not cust:
            raise ExtError(403, "Chỉ khách hàng mới tạo được đơn")
        address = (delivery_address or cust["address"] or "").strip()
        lat = lat if lat is not None else cust["lat"]
        lng = lng if lng is not None else cust["lng"]
        if not address or lat is None or lng is None:
            raise ExtError(422, "Thiếu địa chỉ giao hoặc tọa độ (nhập mới hoặc lưu địa chỉ mặc định trong hồ sơ)")
        ts = now_iso()
        cur = db.execute(
            "INSERT INTO orders(customer_id, delivery_address, lat, lng, deadline, service_s, note, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)", (cust["customer_id"], address, lat, lng, deadline, service_s, note, ts, ts))
        oid = cur.lastrowid
        db.execute("UPDATE orders SET order_code = ? WHERE order_id = ?", (f"ORD{oid:06d}", oid))
        for it in items:
            db.execute("INSERT INTO order_details(order_id, item_name, quantity, weight_kg) VALUES (?,?,?,?)",
                       (oid, it["item_name"], it["quantity"], it.get("weight_kg", 0.0)))
        db.execute("INSERT INTO delivery_progress(order_id, status, note, actor_user_id, created_at) VALUES (?,?,?,?,?)",
                   (oid, "NEW", "Khách hàng tạo đơn", customer_user_id, ts))
    return get_order(db, oid)


def get_order(db: ExtDB, order_id: int) -> Dict[str, Any]:
    o = db.one(
        "SELECT o.*, c.user_id AS customer_user_id, u.full_name AS customer_name FROM orders o "
        "JOIN customers c ON c.customer_id = o.customer_id JOIN users u ON u.user_id = c.user_id "
        "WHERE o.order_id = ?", (order_id,))
    if not o:
        raise ExtError(404, "Không tìm thấy đơn hàng")
    o["status_label"] = ORDER_LABELS[o["status"]]
    o["items"] = db.all("SELECT item_name, quantity, weight_kg FROM order_details WHERE order_id = ?", (order_id,))
    o["progress"] = db.all(
        "SELECT status, note, created_at FROM delivery_progress WHERE order_id = ? ORDER BY progress_id", (order_id,))
    stop = db.one(
        "SELECT rs.route_id, rs.seq, rs.status AS stop_status FROM route_stops rs WHERE rs.order_id = ? "
        "ORDER BY rs.stop_id DESC LIMIT 1", (order_id,))
    o["route"] = stop
    return o


def can_view_order(user: Dict[str, Any], order: Dict[str, Any], db: ExtDB) -> bool:
    if user["role"] in ("admin", "staff", "manager"):
        return True
    if user["role"] == "customer":
        return order["customer_user_id"] == user["user_id"]
    if user["role"] == "shipper":
        return db.one(
            "SELECT 1 FROM route_stops rs JOIN routes r ON r.route_id = rs.route_id "
            "JOIN shippers s ON s.shipper_id = r.shipper_id WHERE rs.order_id = ? AND s.user_id = ?",
            (order["order_id"], user["user_id"])) is not None
    return False


def list_orders(db: ExtDB, user: Dict[str, Any], status: Optional[str] = None) -> List[Dict[str, Any]]:
    sql = ("SELECT o.order_id FROM orders o JOIN customers c ON c.customer_id = o.customer_id WHERE 1=1")
    params: List[Any] = []
    if user["role"] == "customer":
        sql += " AND c.user_id = ?"; params.append(user["user_id"])
    elif user["role"] == "shipper":
        sql += (" AND o.order_id IN (SELECT rs.order_id FROM route_stops rs JOIN routes r ON r.route_id = rs.route_id "
                "JOIN shippers s ON s.shipper_id = r.shipper_id WHERE s.user_id = ?)")
        params.append(user["user_id"])
    if status:
        sql += " AND o.status = ?"; params.append(status)
    sql += " ORDER BY o.order_id DESC"
    return [get_order(db, r["order_id"]) for r in db.all(sql, params)]


def update_order(db: ExtDB, user: Dict[str, Any], order_id: int, *, delivery_address=None, lat=None, lng=None,
                 deadline=None, note=None) -> Dict[str, Any]:
    deadline = validate_deadline(deadline)
    with db.tx():
        order = get_order(db, order_id)
        if not can_view_order(user, order, db) or user["role"] == "shipper":
            raise ExtError(403, "Không có quyền sửa đơn này")
        allowed = {"NEW"} if user["role"] == "customer" else {"NEW", "CONFIRMED"}
        if order["status"] not in allowed:
            raise ExtError(409, f"Không sửa được đơn ở trạng thái '{ORDER_LABELS[order['status']]}'")
        db.execute(
            "UPDATE orders SET delivery_address = COALESCE(?, delivery_address), lat = COALESCE(?, lat), "
            "lng = COALESCE(?, lng), deadline = COALESCE(?, deadline), note = COALESCE(?, note), updated_at = ? "
            "WHERE order_id = ?", (delivery_address, lat, lng, deadline, note, now_iso(), order_id))
    return get_order(db, order_id)


def confirm_order(db: ExtDB, staff_user_id: int, order_id: int) -> Dict[str, Any]:
    with db.tx():
        set_order_status(db, order_id, "CONFIRMED", staff_user_id, "Nhân viên xác nhận đơn")
        notify(db, order_customer_user(db, order_id), "ORDER_CONFIRMED", "Đơn hàng đã được xác nhận",
                f"Đơn {order_code(db, order_id)} đã được xác nhận.", order_id)
    return get_order(db, order_id)


def cancel_order(db: ExtDB, user: Dict[str, Any], order_id: int, reason: Optional[str] = None) -> Dict[str, Any]:
    with db.tx():
        order = get_order(db, order_id)
        if not can_view_order(user, order, db) or user["role"] == "shipper":
            raise ExtError(403, "Không có quyền hủy đơn này")
        st = order["status"]
        if user["role"] == "customer" and st not in ("NEW", "CONFIRMED"):
            raise ExtError(409, "Khách hàng chỉ hủy được đơn chưa phân công; hãy liên hệ nhân viên")
        if st == "ASSIGNED":
            cancel_assigned_stop(db, order)
        set_order_status(db, order_id, "CANCELLED", user["user_id"], reason or "Hủy đơn")
        if user["role"] != "customer":
            notify(db, order["customer_user_id"], "STATUS_UPDATE", "Đơn hàng đã bị hủy",
                    f"Đơn {order['order_code']} đã bị hủy. Lý do: {reason or 'không nêu'}", order_id)
    return get_order(db, order_id)


def cancel_assigned_stop(db: ExtDB, order: Dict[str, Any]) -> None:
    """Đơn đã phân công: chỉ hủy được khi tuyến chưa bắt đầu. Đánh dấu điểm dừng và điểm trong chuyến cũ."""
    stop = db.one("SELECT rs.stop_id, rs.route_id, r.status AS route_status, r.trip_id FROM route_stops rs "
                  "JOIN routes r ON r.route_id = rs.route_id WHERE rs.order_id = ? AND rs.status = 'PENDING' "
                  "ORDER BY rs.stop_id DESC LIMIT 1", (order["order_id"],))
    if not stop:
        return
    if stop["route_status"] != "PLANNED":
        raise ExtError(409, "Tuyến đã bắt đầu giao, không thể hủy đơn")
    db.execute("UPDATE route_stops SET status = 'CANCELLED' WHERE stop_id = ?", (stop["stop_id"],))
    legacy.mark_trip_stop(stop["trip_id"], order["order_code"], "CANCELLED")
    if not db.one("SELECT 1 FROM route_stops WHERE route_id = ? AND status = 'PENDING'", (stop["route_id"],)):
        db.execute("UPDATE routes SET status = 'CANCELLED' WHERE route_id = ?", (stop["route_id"],))
        db.execute("UPDATE shippers SET status = 'AVAILABLE' WHERE shipper_id = "
                   "(SELECT shipper_id FROM routes WHERE route_id = ?)", (stop["route_id"],))
