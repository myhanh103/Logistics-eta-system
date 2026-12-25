import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from logistics.features.tracking import eta_gateway as legacy
from logistics.core import config
from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError
from logistics.features.places import address_check, geo_quality
from logistics.features.audit_log import audit_service as audit
from logistics.features.orders.lifecycle import ORDER_LABELS, reopen_failed_order, set_order_status
from logistics.core.geo import haversine_km
from logistics.features.notifications.notifications import notify, notify_staff, order_code, order_customer_user
from logistics.features.orders.weights import too_heavy_note
from logistics.features.orders.windows import trip_etas


def _within_a_year(moment: datetime) -> bool:
    try:
        return moment.astimezone(timezone.utc) <= datetime.now(timezone.utc) + timedelta(days=366)
    except OverflowError:
        return False


def validate_deadline(deadline: Optional[str]) -> Optional[str]:
    if not deadline:
        return None
    try:
        dt = legacy.parse_timestamp(deadline)
    except ValueError:
        raise ExtError(422, "deadline phải theo định dạng ISO 8601, vd. 2026-12-14T18:00:00+07:00")
    if dt <= datetime.now(timezone.utc):
        raise ExtError(422, "deadline phải ở tương lai")
    if not _within_a_year(dt):
        raise ExtError(422, "deadline phải trong vòng một năm tới")
    return deadline


def validate_window(ready_at: Optional[str], deadline: Optional[str]) -> None:
    try:
        if ready_at and deadline and legacy.parse_timestamp(ready_at) >= legacy.parse_timestamp(deadline):
            raise ExtError(422, "Giờ bắt đầu nhận hàng phải trước hạn giao")
        if ready_at and not _within_a_year(legacy.parse_timestamp(ready_at)):
            raise ExtError(422, "Giờ bắt đầu nhận hàng phải trong vòng một năm tới")
    except ValueError:
        raise ExtError(422, "ready_at phải theo định dạng ISO 8601, vd. 2026-12-14T14:00:00+07:00")


def validate_delivery_point(lat: float, lng: float) -> None:
    result = geo_quality.check_delivery_point(lat, lng)
    if not result.ok:
        raise ExtError(422, result.message)


def create_order(db: ExtDB, customer_user_id: int, *, items: List[Dict[str, Any]], delivery_address: Optional[str],
                 lat: Optional[float], lng: Optional[float], deadline: Optional[str], service_s: float,
                 note: Optional[str], ready_at: Optional[str] = None, pickup_address: Optional[str] = None,
                 pickup_lat: Optional[float] = None, pickup_lng: Optional[float] = None,
                 route_choice: Optional[Dict[str, Any]] = None, recipient_name: Optional[str] = None,
                 recipient_phone: Optional[str] = None) -> Dict[str, Any]:
    deadline = validate_deadline(deadline)
    ready_at = ready_at or None
    validate_window(ready_at, deadline)
    with db.tx():
        cust = db.one("SELECT customer_id, address, lat, lng FROM customers WHERE user_id = ?", (customer_user_id,))
        if not cust:
            raise ExtError(403, "Chỉ khách hàng mới tạo được đơn")
        address = (delivery_address or cust["address"] or "").strip()
        lat = lat if lat is not None else cust["lat"]
        lng = lng if lng is not None else cust["lng"]
        if not address or lat is None or lng is None:
            raise ExtError(422, "Thiếu địa chỉ giao hoặc tọa độ (nhập mới hoặc lưu địa chỉ mặc định trong hồ sơ)")
        validate_delivery_point(lat, lng)
        given = (pickup_address, pickup_lat, pickup_lng, route_choice)
        pickup_address = (pickup_address or "").strip() or None
        if any(v is not None for v in given):
            _check_pickup(pickup_address, pickup_lat, pickup_lng, lat, lng, route_choice)
        ts = now_iso()
        cur = db.execute(
            "INSERT INTO orders(customer_id, delivery_address, lat, lng, deadline, service_s, note, created_at, updated_at, "
            "delivery_code, ready_at, pickup_address, pickup_lat, pickup_lng, route_choice, recipient_name, recipient_phone) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cust["customer_id"], address, lat, lng, deadline, service_s, (note or "").strip() or None, ts, ts, f"{secrets.randbelow(10_000):04d}", ready_at,
             pickup_address, pickup_lat, pickup_lng, json.dumps(route_choice) if route_choice else None,
             (recipient_name or "").strip() or None, recipient_phone))
        oid = cur.lastrowid
        db.execute("UPDATE orders SET order_code = ? WHERE order_id = ?", (f"ORD{oid:06d}", oid))
        _save_address_check(db, oid, address, lat, lng)
        for it in items:
            db.execute("INSERT INTO order_details(order_id, item_name, quantity, weight_kg) VALUES (?,?,?,?)",
                       (oid, it["item_name"], it["quantity"], it.get("weight_kg", 0.0)))
        db.execute("INSERT INTO delivery_progress(order_id, status, note, actor_user_id, created_at) VALUES (?,?,?,?,?)",
                   (oid, "NEW", "Khách hàng tạo đơn", customer_user_id, ts))
        if pickup_lat is None or not config.AUTO_DISPATCH:
            notify_staff(db, "NEW_ORDER", "Đơn mới chờ xác nhận", f"Đơn ORD{oid:06d} giao tới {address}. Vào Đơn hàng để xác nhận.", oid)
    return get_order(db, oid, {"user_id": customer_user_id})


def _check_pickup(address, lat, lng, to_lat: float, to_lng: float, choice) -> None:
    if not address or lat is None or lng is None:
        raise ExtError(422, "Điểm lấy hàng cần đủ địa chỉ và vị trí trên bản đồ")
    result = geo_quality.check_delivery_point(lat, lng)
    if not result.ok:
        raise ExtError(422, f"Điểm lấy hàng: {result.message}")
    if haversine_km(lat, lng, to_lat, to_lng) < 0.02:
        raise ExtError(422, "Điểm lấy hàng và điểm giao đang trùng nhau")
    if choice:
        (x1, y1), (x2, y2) = choice["geometry"]["coordinates"][0], choice["geometry"]["coordinates"][-1]
        if haversine_km(lat, lng, y1, x1) > 1 or haversine_km(to_lat, to_lng, y2, x2) > 1:
            raise ExtError(422, "Đường đã chọn không nối điểm lấy với điểm giao; hãy chọn lại")


def _save_address_check(db: ExtDB, order_id: int, address: str, lat: float, lng: float) -> None:
    result = address_check.check(address, lat, lng)
    db.execute("UPDATE orders SET address_status = ?, address_note = ? WHERE order_id = ?",
               (result["status"], result["note"], order_id))


def get_order(db: ExtDB, order_id: int, viewer: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    o = db.one(
        "SELECT o.*, c.user_id AS customer_user_id, u.full_name AS customer_name FROM orders o "
        "JOIN customers c ON c.customer_id = o.customer_id JOIN users u ON u.user_id = c.user_id "
        "WHERE o.order_id = ?", (order_id,))
    if not o:
        raise ExtError(404, "Không tìm thấy đơn hàng")
    code = o.pop("delivery_code")
    o["needs_code"] = code is not None and config.DELIVERY_CODE
    if viewer and viewer["user_id"] == o["customer_user_id"] and o["needs_code"]:
        o["delivery_code"] = code
    o["status_label"] = ORDER_LABELS[o["status"]]
    o["items"] = db.all("SELECT item_name, quantity, weight_kg FROM order_details WHERE order_id = ?", (order_id,))
    o["progress"] = db.all(
        "SELECT status, note, reason_code, created_at FROM delivery_progress WHERE order_id = ? ORDER BY progress_id", (order_id,))
    stop = db.one(
        "SELECT rs.route_id, rs.seq, rs.status AS stop_status, r.trip_id FROM route_stops rs "
        "JOIN routes r ON r.route_id = rs.route_id WHERE rs.order_id = ? ORDER BY rs.stop_id DESC LIMIT 1", (order_id,))
    o["route"] = {k: v for k, v in stop.items() if k != "trip_id"} if stop else None
    o["route_choice"] = json.loads(o["route_choice"]) if o["route_choice"] else None
    from logistics.features.delivery_routes.routes_service import waiting_for_pickup
    o["waiting_for_pickup"] = waiting_for_pickup(db, o)
    o["waiting_note"] = too_heavy_note(db, order_id) if o["status"] == "CONFIRMED" and o["waiting_for_pickup"] else None
    o["delivered"] = db.one(
        "SELECT rs.completed_at AS at, u.full_name AS shipper_name FROM route_stops rs JOIN routes r ON r.route_id = rs.route_id "
        "JOIN shippers s ON s.shipper_id = r.shipper_id JOIN users u ON u.user_id = s.user_id "
        "WHERE rs.order_id = ? AND rs.status = 'COMPLETED'", (order_id,)) if o["status"] == "DELIVERED" else None
    o["shipper"] = db.one(
        "SELECT u.full_name, u.phone, v.plate_number, v.vehicle_type FROM routes r JOIN shippers s ON s.shipper_id = r.shipper_id "
        "JOIN users u ON u.user_id = s.user_id LEFT JOIN vehicles v ON v.assigned_shipper_id = s.shipper_id WHERE r.route_id = ?",
        (stop["route_id"],)) if stop and o["status"] in ("ASSIGNED", "IN_DELIVERY") else None
    o["eta"], o["eta_reason"] = _customer_eta(db, o, stop)
    return o


def _route_stops(db: ExtDB, route_id: int) -> List[Dict[str, Any]]:
    return db.all("SELECT rs.status, rs.arrived_at, o.order_code, o.ready_at, o.deadline FROM route_stops rs "
                  "JOIN orders o ON o.order_id = rs.order_id WHERE rs.route_id = ? ORDER BY rs.seq", (route_id,))


def _silent_minutes(since: str) -> float:
    return (datetime.now(timezone.utc) - legacy.parse_timestamp(since)).total_seconds() / 60


def _customer_eta(db: ExtDB, order: Dict[str, Any], stop: Optional[Dict[str, Any]]):
    if order["status"] != "IN_DELIVERY":
        return None, "ETA chỉ có khi đơn đang được giao"
    trip = legacy.get_trip(stop["trip_id"]) if stop and stop.get("trip_id") else None
    if not trip or not trip.get("last_timestamp"):
        return None, "Chưa có vị trí GPS của xe để tính ETA"
    last = db.one("SELECT created_at FROM gps_locations WHERE route_id = ? ORDER BY gps_id DESC LIMIT 1", (stop["route_id"],))
    if last and _silent_minutes(last["created_at"]) > config.GPS_LOST_AFTER_MIN:
        seen = legacy.parse_timestamp(last["created_at"]).astimezone(timezone(timedelta(hours=7)))
        return None, f"Mất tín hiệu của xe từ {seen:%H:%M}, sẽ báo giờ tới khi có lại tín hiệu"
    if trip.get("eta_stale"):
        return None, "Kế hoạch giao vừa thay đổi, ETA đang được tính lại"
    e = next((x for x in trip_etas(trip, _route_stops(db, stop["route_id"])) if x["order_id"] == order["order_code"]), None)
    if not e:
        return None, "Chưa có ETA cho điểm giao này"
    arrival = legacy.parse_timestamp(trip["last_timestamp"]) + timedelta(minutes=e["eta_min"])
    return {"eta_min": e["eta_min"], "predicted_arrival": arrival.isoformat(), "delay_risk": e.get("delay_risk"),
            "distance_km": e.get("distance_km"), "as_of": trip["last_timestamp"]}, None


def can_view_order(user: Dict[str, Any], order: Dict[str, Any], db: ExtDB) -> bool:
    if user["role"] in ("admin", "manager"):
        return True
    if user["role"] == "customer":
        return order["customer_user_id"] == user["user_id"]
    if user["role"] == "shipper":
        return db.one(
            "SELECT 1 FROM route_stops rs JOIN routes r ON r.route_id = rs.route_id "
            "JOIN shippers s ON s.shipper_id = r.shipper_id WHERE rs.order_id = ? AND s.user_id = ? AND rs.status != 'CANCELLED'",
            (order["order_id"], user["user_id"])) is not None
    return False


def list_orders(db: ExtDB, user: Dict[str, Any], status: Optional[str] = None) -> List[Dict[str, Any]]:
    sql = ("SELECT o.order_id FROM orders o JOIN customers c ON c.customer_id = o.customer_id WHERE 1=1")
    params: List[Any] = []
    if user["role"] == "customer":
        sql += " AND c.user_id = ?"; params.append(user["user_id"])
    elif user["role"] == "shipper":
        sql += (" AND o.order_id IN (SELECT rs.order_id FROM route_stops rs JOIN routes r ON r.route_id = rs.route_id "
                "JOIN shippers s ON s.shipper_id = r.shipper_id WHERE s.user_id = ? AND rs.status != 'CANCELLED')")
        params.append(user["user_id"])
    if status:
        sql += " AND o.status = ?"; params.append(status)
    sql += " ORDER BY o.order_id DESC"
    return [get_order(db, r["order_id"], user) for r in db.all(sql, params)]


def update_order(db: ExtDB, user: Dict[str, Any], order_id: int, *, delivery_address=None, lat=None, lng=None,
                 deadline=None, note=None, ready_at=None) -> Dict[str, Any]:
    deadline = validate_deadline(deadline)
    with db.tx():
        order = get_order(db, order_id)
        if not can_view_order(user, order, db) or user["role"] == "shipper":
            raise ExtError(403, "Không có quyền sửa đơn này")
        allowed = {"NEW"} if user["role"] == "customer" else {"NEW", "CONFIRMED"}
        if order["status"] not in allowed:
            raise ExtError(409, f"Không sửa được đơn ở trạng thái '{ORDER_LABELS[order['status']]}'")
        if lat is not None or lng is not None:
            validate_delivery_point(order["lat"] if lat is None else lat, order["lng"] if lng is None else lng)
        validate_window(ready_at or order["ready_at"], deadline or order["deadline"])
        db.execute(
            "UPDATE orders SET ready_at = COALESCE(?, ready_at), delivery_address = COALESCE(?, delivery_address), lat = COALESCE(?, lat), "
            "lng = COALESCE(?, lng), deadline = COALESCE(?, deadline), note = COALESCE(?, note), updated_at = ? "
            "WHERE order_id = ?", (ready_at or None, delivery_address, lat, lng, deadline, note, now_iso(), order_id))
        if order["route_choice"] and (lat is not None or lng is not None):
            db.execute("UPDATE orders SET route_choice = NULL WHERE order_id = ?", (order_id,))
        if delivery_address is not None or lat is not None or lng is not None:
            now = db.one("SELECT delivery_address, lat, lng FROM orders WHERE order_id = ?", (order_id,))
            _save_address_check(db, order_id, now["delivery_address"], now["lat"], now["lng"])
        audit.record(db, user["user_id"], "ORDER_UPDATED", "order", order_id, f"{order['order_code']}: " + audit.changes(
            delivery_address=delivery_address, lat=lat, lng=lng, deadline=deadline, ready_at=ready_at, note=note))
    return get_order(db, order_id, user)


def confirm_order(db: ExtDB, staff_user_id: int, order_id: int) -> Dict[str, Any]:
    with db.tx():
        set_order_status(db, order_id, "CONFIRMED", staff_user_id, "Nhân viên xác nhận đơn")
        audit.record(db, staff_user_id, "ORDER_CONFIRMED", "order", order_id, order_code(db, order_id))
        notify(db, order_customer_user(db, order_id), "ORDER_CONFIRMED", "Đơn hàng đã được xác nhận",
                f"Đơn {order_code(db, order_id)} đã được xác nhận.", order_id)
    return get_order(db, order_id)


def cancel_order(db: ExtDB, user: Dict[str, Any], order_id: int, reason: Optional[str] = None) -> Dict[str, Any]:
    with db.tx():
        order = get_order(db, order_id)
        if not can_view_order(user, order, db) or user["role"] == "shipper":
            raise ExtError(403, "Không có quyền hủy đơn này")
        st = order["status"]
        if user["role"] == "customer" and st not in ("NEW", "CONFIRMED", *(("ASSIGNED",) if order["pickup_lat"] is not None else ())):
            raise ExtError(409, f"Đơn đang ở trạng thái '{ORDER_LABELS[st]}' nên bạn không tự hủy được nữa. Hãy liên hệ quản lý")
        if st == "ASSIGNED":
            cancel_assigned_stop(db, order, user["user_id"])
        set_order_status(db, order_id, "CANCELLED", user["user_id"], reason or "Hủy đơn")
        audit.record(db, user["user_id"], "ORDER_CANCELLED", "order", order_id, f"{order['order_code']}: {reason or 'không nêu lý do'}")
        if user["role"] != "customer":
            notify(db, order["customer_user_id"], "STATUS_UPDATE", "Đơn hàng đã bị hủy",
                    f"Đơn {order['order_code']} đã bị hủy. Lý do: {reason or 'không nêu'}", order_id)
    return get_order(db, order_id)


def redeliver_order(db: ExtDB, staff_user_id: int, order_id: int, reason: Optional[str] = None) -> Dict[str, Any]:
    with db.tx():
        reopen_failed_order(db, order_id, staff_user_id, f"Giao lại: {reason}" if reason else "Nhân viên cho giao lại")
        db.execute("UPDATE exceptions SET status = 'RESOLVED', resolved_at = ?, resolved_by = ? WHERE order_id = ? "
                   "AND status = 'OPEN' AND category IN ('WRONG_ADDRESS','CUSTOMER_UNAVAILABLE')",
                   (now_iso(), staff_user_id, order_id))
        audit.record(db, staff_user_id, "ORDER_REDELIVER", "order", order_id, reason or "giao lại sau khi thất bại")
        notify(db, order_customer_user(db, order_id), "STATUS_UPDATE", "Đơn hàng sẽ được giao lại",
               f"Đơn {order_code(db, order_id)} sẽ được sắp xếp giao lại.", order_id)
        from logistics.features.dispatch import instant_service
        db.after_commit(lambda: instant_service.retry_waiting(db))
    return get_order(db, order_id)


def cancel_assigned_stop(db: ExtDB, order: Dict[str, Any], actor: int) -> None:
    stop = db.one("SELECT rs.stop_id, rs.route_id, r.status AS route_status, r.trip_id FROM route_stops rs "
                  "JOIN routes r ON r.route_id = rs.route_id WHERE rs.order_id = ? AND rs.status = 'PENDING' "
                  "ORDER BY rs.stop_id DESC LIMIT 1", (order["order_id"],))
    if not stop:
        return
    if stop["route_status"] != "PLANNED":
        raise ExtError(409, "Tuyến đã bắt đầu giao, không thể hủy đơn")
    db.execute("UPDATE route_stops SET status = 'CANCELLED' WHERE stop_id = ?", (stop["stop_id"],))
    from logistics.features.delivery_routes.routes_service import after_commit_sync, cancel_route_in_tx
    after_commit_sync(db, stop["route_id"])
    if not db.one("SELECT 1 FROM route_stops WHERE route_id = ? AND status = 'PENDING'", (stop["route_id"],)):
        cancel_route_in_tx(db, stop["route_id"], actor, "Đơn cuối cùng của tuyến đã bị hủy")
    else:
        shipper = db.one("SELECT s.user_id FROM routes r JOIN shippers s ON s.shipper_id = r.shipper_id WHERE r.route_id = ?", (stop["route_id"],))
        notify(db, shipper["user_id"], "ASSIGNMENT", "Một đơn đã bị hủy",
               f"Tuyến #{stop['route_id']} bỏ đơn {order['order_code']}. Không cần lấy và giao đơn này nữa.")
