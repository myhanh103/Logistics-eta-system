import hmac
import json
import logging
import math
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from logistics.features.tracking import eta_gateway as legacy
from logistics.core import config
from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError
from logistics.core.ratelimit import code_limiter
from logistics.features.audit_log import audit_service as audit
from logistics.features.fleet.zones_service import find_violations
from logistics.features.tracking.alerts_service import resolve_alerts
from logistics.core.geo import haversine_km
from logistics.features.orders.lifecycle import FAIL_REASONS, release_order, set_order_status
from logistics.features.orders.weights import total_kg
from logistics.features.orders.windows import trip_etas
from logistics.features.notifications.notifications import notify, notify_staff, order_customer_user
from logistics.features.dispatch import heuristic

logger = logging.getLogger("logistics")


def _check_capacity(db: ExtDB, shipper_id: int, order_ids: List[int]) -> None:
    vehicle = db.one("SELECT capacity_kg, plate_number FROM vehicles WHERE assigned_shipper_id = ?", (shipper_id,))
    if not vehicle or vehicle["capacity_kg"] is None:
        return
    total = total_kg(db, order_ids)
    if total > vehicle["capacity_kg"] + 1e-9:
        raise ExtError(
            422,
            f"Tổng khối lượng đơn ({total:g} kg) vượt tải trọng xe {vehicle['plate_number']} "
            f"({vehicle['capacity_kg']:g} kg)",
        )


def _check_restricted_zones(db: ExtDB, shipper_id: int, depot: Dict[str, float], orders: List[Dict[str, Any]]) -> None:
    vehicle = db.one("SELECT vehicle_type FROM vehicles WHERE assigned_shipper_id = ?", (shipper_id,))
    if not vehicle:
        return
    points = [("Kho hàng", depot["lat"], depot["lng"])]
    points += [(o["order_code"], o["lat"], o["lng"]) for o in orders]
    violations = find_violations(db, vehicle["vehicle_type"], points)
    if violations:
        detail = "; ".join(f"{v['point']} nằm trong khu vực cấm '{v['zone']}'" for v in violations)
        raise ExtError(422, f"Xe loại {vehicle['vehicle_type']} không được vào một số điểm của tuyến: {detail}")


def is_stop_done(stop: Dict[str, Any]) -> bool:
    return stop["status"] != "PENDING"


def has_open_stops(db: ExtDB, route_id: int) -> bool:
    return any(not is_stop_done(r) for r in db.all("SELECT status FROM route_stops WHERE route_id = ?", (route_id,)))


def upcoming_stops(route: Dict[str, Any], trip: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    pending = [s for s in route["stops"] if not is_stop_done(s)]
    if trip is None and route.get("trip_id"):
        trip = legacy.get_trip(route["trip_id"])
    loc = (trip or {}).get("last_location")
    if not trip or not loc:
        return pending
    keep = {s["order_id"] for s in legacy.eta_stops(trip, loc["lat"], loc["lng"])}
    left = {s["order_id"] for s in trip["stops"] if s["status"] == "ARRIVED"} - keep
    return [s for s in pending if s["order_code"] not in left]


def remaining_service_s(stop: Dict[str, Any], now) -> float:
    service = float(stop.get("service_s") or 0.0)
    if service and stop.get("arrived_at"):
        service -= max(0.0, (now - legacy.parse_timestamp(stop["arrived_at"])).total_seconds())
    return max(0.0, service)


def sync_trip_from_route(db: ExtDB, route_id: int) -> None:
    route = db.one("SELECT trip_id FROM routes WHERE route_id = ?", (route_id,))
    if not route:
        return

    def read_route():
        r = db.one("SELECT status FROM routes WHERE route_id = ?", (route_id,))
        stops = db.all("SELECT rs.status, rs.completed_at, rs.pickup_id, rs.via_done_at, o.route_choice, o.order_code, o.lat, o.lng, "
                       "o.deadline, o.service_s "
                       "FROM route_stops rs JOIN orders o ON o.order_id = rs.order_id WHERE rs.route_id = ? "
                       "ORDER BY rs.seq", (route_id,))
        for p in db.all("SELECT * FROM pickups WHERE route_id = ? ORDER BY pickup_id", (route_id,)):
            at = next((i for i, s in enumerate(stops) if s.get("pickup_id") == p["pickup_id"]), len(stops))
            needed = any(s.get("pickup_id") == p["pickup_id"] and not is_stop_done(s) for s in stops)
            stops.insert(at, pickup_stop(p, needed))
        for i in reversed(range(len(stops))):
            if stops[i].get("route_choice") and stops[i]["pickup_id"]:
                stops.insert(i, via_stop(stops[i]))
        return {"cancelled": r["status"] == "CANCELLED", "stops": stops}
    legacy.sync_trip_stops(route["trip_id"], read_route)


def pickup_stop(p: Dict[str, Any], needed: bool = True) -> Dict[str, Any]:
    return {"order_code": f"LAY-HANG-{p['pickup_id']}", "lat": p["lat"], "lng": p["lng"], "deadline": None,
            "service_s": config.PICKUP_S, "status": "COMPLETED" if p["confirmed_at"] else "PENDING" if needed else "CANCELLED",
            "completed_at": p["confirmed_at"]}


VIA = "QUA-"


def via_point(route_choice: Dict[str, Any]) -> Dict[str, float]:
    pts = route_choice["geometry"]["coordinates"]
    legs = [haversine_km(a[1], a[0], b[1], b[0]) for a, b in zip(pts, pts[1:])]
    left = sum(legs) / 2
    for (a, b), km in zip(zip(pts, pts[1:]), legs):
        if km and left <= km:
            return {"lat": a[1] + (b[1] - a[1]) * left / km, "lng": a[0] + (b[0] - a[0]) * left / km}
        left -= km
    return {"lat": pts[-1][1], "lng": pts[-1][0]}


def via_stop(s: Dict[str, Any]) -> Dict[str, Any]:
    done = s["via_done_at"] or s["completed_at"]
    status = "CANCELLED" if s["status"] == "CANCELLED" else "COMPLETED" if done or is_stop_done(s) else "PENDING"
    return {"order_code": VIA + s["order_code"], **via_point(json.loads(s["route_choice"])), "deadline": None, "service_s": 0,
            "status": status, "completed_at": done}


def leave_via_behind(db: ExtDB, route: Dict[str, Any], lat: float, lng: float) -> None:
    picked = {p["pickup_id"]: p for p in route["pickups"] if p["confirmed_at"]}
    passed = []
    for s in route["stops"]:
        if s["status"] == "PENDING" and s["route_choice"] and s["pickup_id"] in picked and not s["via_done_at"]:
            to_drop = [haversine_km(x["lat"], x["lng"], s["lat"], s["lng"])
                       for x in ({"lat": lat, "lng": lng}, via_point(s["route_choice"]), picked[s["pickup_id"]])]
            if to_drop[0] < 0.7 * min(to_drop[1:]):
                passed.append(s["order_id"])
    if passed:
        with db.tx():
            for oid in passed:
                db.execute("UPDATE route_stops SET via_done_at = ? WHERE route_id = ? AND order_id = ?", (now_iso(), route["route_id"], oid))
            after_commit_sync(db, route["route_id"])


def next_order_eta(etas: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not etas or not etas[0]["order_id"].startswith(VIA):
        return None
    return next((e for e in etas if not e["order_id"].startswith(VIA)), None)


def after_commit_sync(db: ExtDB, route_id: int) -> None:
    db.after_commit(lambda: sync_trip_from_route(db, route_id))


def notify_on_the_way(db: ExtDB, order_id: int, order_code: str) -> None:
    notify(db, order_customer_user(db, order_id), "STATUS_UPDATE", "Đơn hàng đang được giao",
           f"Đơn {order_code} đang trên đường giao đến bạn.{_code_reminder(db, order_id)}", order_id)


def _notify_started(db: ExtDB, route: Dict[str, Any], stop: Dict[str, Any]) -> None:
    if any(p["pickup_id"] == stop["pickup_id"] and not p["confirmed_at"] and not p["from_route_id"] for p in route["pickups"]):
        notify(db, order_customer_user(db, stop["order_id"]), "STATUS_UPDATE", "Shipper đang tới lấy hàng",
               f"Shipper đang tới điểm lấy hàng của đơn {stop['order_code']}.", stop["order_id"])
    else:
        notify_on_the_way(db, stop["order_id"], stop["order_code"])


def _code_reminder(db: ExtDB, order_id: int) -> str:
    code = db.one("SELECT delivery_code FROM orders WHERE order_id = ?", (order_id,))["delivery_code"]
    return f" Đọc mã {code} cho shipper khi nhận hàng." if code and config.DELIVERY_CODE else ""


def start_delivery_if_running(db: ExtDB, route: Dict[str, Any], order: Dict[str, Any], actor: int) -> None:
    if route["status"] != "IN_PROGRESS":
        return
    set_order_status(db, order["order_id"], "IN_DELIVERY", actor, "Thêm vào tuyến đang giao")
    notify_on_the_way(db, order["order_id"], order["order_code"])


_TEMP_SEQ_BASE = 10_000


def apply_stop_sequence(db: ExtDB, route_id: int, order_codes: List[str]) -> None:
    rows = db.all("SELECT rs.stop_id, rs.seq, rs.status, o.order_code FROM route_stops rs "
                  "JOIN orders o ON o.order_id = rs.order_id WHERE rs.route_id = ?", (route_id,))
    movable = {s["order_code"] for s in upcoming_stops(get_route(db, route_id, with_live=False))}
    pending_by_code = {r["order_code"]: r["stop_id"] for r in rows if r["order_code"] in movable}
    if sorted(pending_by_code) != sorted(order_codes):
        raise ExtError(409, "Các điểm đang chờ giao của tuyến đã thay đổi; không áp dụng được thứ tự này")
    locked_seqs = [r["seq"] for r in rows if r["order_code"] not in movable]
    offset = max(locked_seqs) if locked_seqs else 0
    for i, code in enumerate(order_codes):
        db.execute("UPDATE route_stops SET seq = ? WHERE stop_id = ?", (_TEMP_SEQ_BASE + i, pending_by_code[code]))
    for i, code in enumerate(order_codes):
        db.execute("UPDATE route_stops SET seq = ? WHERE stop_id = ?", (offset + i + 1, pending_by_code[code]))
    after_commit_sync(db, route_id)


_VEHICLE_BLOCKED = {"MAINTENANCE": "đang bảo trì", "INACTIVE": "ngừng hoạt động"}


def _check_vehicle(db: ExtDB, shipper_id: int) -> Dict[str, Any]:
    vehicle = db.one("SELECT plate_number, vehicle_type, capacity_kg, status FROM vehicles WHERE assigned_shipper_id = ?", (shipper_id,))
    if not vehicle:
        raise ExtError(409, "Shipper chưa được gán xe (Quản lý phương tiện); gán xe trước khi tạo tuyến")
    if vehicle["status"] != "ACTIVE":
        raise ExtError(409, f"Xe {vehicle['plate_number']} {_VEHICLE_BLOCKED.get(vehicle['status'], vehicle['status'])}, "
                            "không nhận tuyến mới")
    return vehicle


def _unweighed_warnings(db: ExtDB, orders: List[Dict[str, Any]]) -> List[str]:
    out = []
    for o in orders:
        if total_kg(db, [o["order_id"]]) <= 0:
            out.append(f"Đơn {o['order_code']} chưa khai cân nặng: tính 0 kg khi kiểm tải trọng")
    return out


def waiting_for_pickup(db: ExtDB, order: Dict[str, Any]) -> bool:
    return order["pickup_lat"] is not None and not db.one(
        "SELECT 1 FROM route_stops rs JOIN pickups p ON p.pickup_id = rs.pickup_id WHERE rs.order_id = ? AND p.confirmed_at IS NOT NULL",
        (order["order_id"],))


def refuse_waiting_for_pickup(db: ExtDB, order: Dict[str, Any]) -> None:
    if waiting_for_pickup(db, order):
        raise ExtError(409, f"Đơn {order['order_code']} phải lấy hàng tại {order['pickup_address']}, không có ở kho. "
                            "Hãy dùng nút \"Tìm shipper\" của đơn")


def _validate_new_route(db: ExtDB, shipper_id: int, order_ids: List[int], depot: Dict[str, float], queued: bool = False,
                        has_pickup: bool = False):
    shipper = db.one("SELECT s.*, u.full_name, u.is_active FROM shippers s JOIN users u ON u.user_id = s.user_id "
                     "WHERE s.shipper_id = ?", (shipper_id,))
    if not shipper:
        raise ExtError(404, "Không tìm thấy shipper")
    if not shipper["is_active"]:
        raise ExtError(409, "Tài khoản shipper đang bị khoá hoặc chưa được duyệt")
    if shipper["status"] != "AVAILABLE" and not queued:
        raise ExtError(409, "Shipper đang bận với tuyến khác")
    _check_vehicle(db, shipper_id)
    orders = []
    for oid in order_ids:
        o = db.one("SELECT * FROM orders WHERE order_id = ?", (oid,))
        if not o:
            raise ExtError(404, f"Không tìm thấy đơn {oid}")
        if o["status"] != "CONFIRMED":
            raise ExtError(409, f"Đơn {o['order_code']} chưa ở trạng thái 'Đã xác nhận'")
        if not has_pickup:
            refuse_waiting_for_pickup(db, o)
        orders.append(o)
    _check_capacity(db, shipper_id, order_ids)
    _check_restricted_zones(db, shipper_id, depot, orders)
    return shipper, orders, _unweighed_warnings(db, orders)


def _in_sequence(orders: List[Dict[str, Any]], seq: Optional[List[str]]) -> List[Dict[str, Any]]:
    if not seq:
        return orders
    by_code = {o["order_code"]: o for o in orders}
    return [by_code[c] for c in seq]


def _trip_stops(orders: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{"order_id": o["order_code"], "lat": o["lat"], "lng": o["lng"], "deadline": o["deadline"],
             "service_s": o["service_s"]} for o in orders]


def vehicle_type(db: ExtDB, shipper_id: int) -> Optional[str]:
    row = db.one("SELECT vehicle_type FROM vehicles WHERE assigned_shipper_id = ?", (shipper_id,))
    return row and row["vehicle_type"]


def add_pickup(db: ExtDB, route_id: int, pickup: Dict[str, Any]) -> int:
    return db.execute("INSERT INTO pickups(route_id, from_route_id, lat, lng, created_at, address) VALUES (?,?,?,?,?,?)",
                      (route_id, pickup.get("from_route_id"), pickup["lat"], pickup["lng"], now_iso(), pickup.get("address"))).lastrowid


def vn_midnight() -> datetime:
    today = datetime.now(timezone(timedelta(hours=7))).replace(hour=0, minute=0, second=0, microsecond=0)
    return today.astimezone(timezone.utc)


def driven_today_s(db: ExtDB, shipper_id: int) -> int:
    midnight, now = vn_midnight(), datetime.now(timezone.utc)
    since = midnight.isoformat(timespec="seconds")
    return round(sum(((legacy.parse_timestamp(r["completed_at"]) if r["completed_at"] else now)
                      - max(midnight, legacy.parse_timestamp(r["started_at"]))).total_seconds()
                     for r in db.all("SELECT started_at, completed_at FROM routes WHERE shipper_id = ? AND started_at IS NOT NULL "
                                     "AND COALESCE(completed_at, ?) >= ?", (shipper_id, since, since))))


def _shift_warning(db: ExtDB, shipper_id: int, plan: Dict[str, Any], stops: List[Dict[str, Any]]) -> List[str]:
    drive_s = (plan["osrm_duration_min"] * 60 if plan.get("osrm_duration_min") is not None
               else plan["distance_km"] / heuristic.FALLBACK_SPEED_KMH * 3600)
    need_h = (drive_s + sum(s["service_s"] for s in stops) + driven_today_s(db, shipper_id)) / 3600
    limit = db.one("SELECT shift_hours FROM shippers WHERE shipper_id = ?", (shipper_id,))["shift_hours"]
    return [f"Vượt giờ làm: cần ít nhất {need_h:.1f} giờ, shipper này được {limit:g} giờ mỗi ngày"] if need_h > limit else []


def create_route(db: ExtDB, staff_user_id: Optional[int], *, shipper_id: int, order_ids: List[int],
                 depot: Dict[str, float], optimize: bool, planned: bool = False,
                 pickup: Optional[Dict[str, Any]] = None, trip_no: int = 1) -> Dict[str, Any]:
    if not order_ids:
        raise ExtError(422, "Cần ít nhất một đơn")
    if len(set(order_ids)) != len(order_ids):
        raise ExtError(422, "Danh sách đơn bị trùng")
    if len(order_ids) > legacy.max_stops_per_trip():
        raise ExtError(422, f"Một tuyến tối đa {legacy.max_stops_per_trip()} điểm")

    _, orders, _ = _validate_new_route(db, shipper_id, order_ids, depot, trip_no > 1, bool(pickup))
    seq: Optional[List[str]] = None
    heuristic_used = False
    note = heuristic.HEURISTIC_NOTE
    if planned:
        pass
    elif optimize and len(orders) > 1 and (any(o["ready_at"] for o in orders)
                                           or len(orders) > config.MAX_OPTIMIZE_STOPS and any(o["deadline"] for o in orders)):
        with legacy.vehicle_routing(vehicle_type(db, shipper_id)):
            seq = heuristic.optimize_with_windows(depot, orders, datetime.now(timezone.utc))
        heuristic_used = True
        note = heuristic.WINDOW_NOTE if any(o["ready_at"] for o in orders) else heuristic.DEADLINE_NOTE
    elif optimize and len(orders) > config.MAX_OPTIMIZE_STOPS:
        with legacy.vehicle_routing(vehicle_type(db, shipper_id)):
            seq, heuristic_used = heuristic.optimize_order(depot, orders), True
    elif optimize:
        with legacy.vehicle_routing(vehicle_type(db, shipper_id)):
            seq = legacy.optimize_sequence(depot, orders)
        if not seq or sorted(seq) != sorted(o["order_code"] for o in orders):
            seq, heuristic_used = None, False
    plan_stops = _trip_stops(_in_sequence(orders, seq))
    with legacy.vehicle_routing(vehicle_type(db, shipper_id)):
        plan = legacy.plan_trip(depot, [pickup, *plan_stops] if pickup else plan_stops)

    route_id: Optional[int] = None
    trip_id: Optional[str] = None
    try:
        with db.tx():
            shipper, orders, warnings = _validate_new_route(db, shipper_id, order_ids, depot, trip_no > 1, bool(pickup))
            orders = _in_sequence(orders, seq)
            trip_stops = _trip_stops(orders)
            if trip_stops != plan_stops:
                raise ExtError(409, "Thông tin đơn đã thay đổi trong lúc tính tuyến; vui lòng tạo lại tuyến")
            ts = now_iso()
            cur = db.execute(
                "INSERT INTO routes(shipper_id, depot_lat, depot_lng, optimized, created_by, created_at, trip_no) VALUES (?,?,?,?,?,?,?)",
                (shipper_id, depot["lat"], depot["lng"], 1 if seq or planned else 0, staff_user_id, ts, trip_no))
            route_id = cur.lastrowid
            trip_id = f"RT-{route_id}-{secrets.token_hex(3)}"
            legacy.create_trip(trip_id, shipper["vehicle_id"], depot, trip_stops, plan=plan)
            db.execute("UPDATE routes SET trip_id = ? WHERE route_id = ?", (trip_id, route_id))
            pickup_id = add_pickup(db, route_id, pickup) if pickup else None
            for seq_no, o in enumerate(orders, start=1):
                db.execute("INSERT INTO route_stops(route_id, order_id, seq, pickup_id) VALUES (?,?,?,?)",
                           (route_id, o["order_id"], seq_no, pickup_id))
                set_order_status(db, o["order_id"], "ASSIGNED", staff_user_id, f"Phân công cho {shipper['full_name']}")
            if pickup:
                after_commit_sync(db, route_id)
            db.execute("UPDATE shippers SET status = 'BUSY' WHERE shipper_id = ?", (shipper_id,))
            notify(db, shipper["user_id"], "ASSIGNMENT", "Bạn được phân công tuyến mới",
                    f"Tuyến #{route_id} gồm {len(orders)} điểm giao." + (f" Đây là lượt {trip_no}: chạy sau khi xong lượt trước." if trip_no > 1 else ""))
            audit.record(db, staff_user_id, "ROUTE_CREATED", "route", route_id,
                        f"Gán cho {shipper['full_name']} ({len(orders)} điểm{', đã sắp thứ tự' if seq or planned else ''})")
    except BaseException:
        if trip_id:
            legacy.delete_trip(trip_id)
        raise
    if heuristic_used:
        warnings = [*warnings, note]
    if not planned:
        warnings = [*warnings, *_shift_warning(db, shipper_id, plan, plan_stops)]
    return {**get_route(db, route_id), "warnings": warnings}


def release_stops(db: ExtDB, route_id: int, stops: List[Dict[str, Any]], actor: int, reason: str) -> None:
    for s in stops:
        db.execute("UPDATE route_stops SET status = 'CANCELLED' WHERE route_id = ? AND order_id = ?", (route_id, s["order_id"]))
        release_order(db, s["order_id"], actor, f"Tuyến #{route_id} bị hủy: {reason}")
        resolve_alerts(db, s["order_id"])
        waiting = waiting_for_pickup(db, db.one("SELECT order_id, pickup_lat FROM orders WHERE order_id = ?", (s["order_id"],)))
        title, text = (("Đang tìm shipper khác", "chưa được lấy hàng. Hệ thống đang tìm shipper khác, bạn không cần đặt lại.") if waiting
                       else ("Đơn hàng sẽ được giao lại", "tạm dừng giao và sẽ được phân công lại."))
        notify(db, order_customer_user(db, s["order_id"]), "STATUS_UPDATE", title, f"Đơn {s['order_code']} {text}", s["order_id"])


def _look_for_waiting(db: ExtDB) -> None:
    from logistics.features.dispatch import instant_service
    db.after_commit(lambda: instant_service.retry_waiting(db))


def free_shipper_if_idle(db: ExtDB, shipper_id: int) -> None:
    db.execute("UPDATE shippers SET status = 'AVAILABLE' WHERE shipper_id = ? AND NOT EXISTS (SELECT 1 FROM routes "
               "WHERE shipper_id = ? AND status IN ('PLANNED','IN_PROGRESS'))", (shipper_id, shipper_id))
    _look_for_waiting(db)


def cancel_route_in_tx(db: ExtDB, route_id: int, actor: int, reason: str) -> Dict[str, Any]:
    route = get_route(db, route_id, with_live=False)
    if route["status"] not in ("PLANNED", "IN_PROGRESS"):
        raise ExtError(409, "Tuyến đã kết thúc hoặc đã hủy")
    released = [s for s in route["stops"] if s["status"] == "PENDING"]
    release_stops(db, route_id, released, actor, reason)
    db.execute("UPDATE routes SET status = 'CANCELLED', completed_at = ? WHERE route_id = ?", (now_iso(), route_id))
    free_shipper_if_idle(db, route["shipper_id"])
    db.execute("UPDATE reopt_suggestions SET status = 'REJECTED', decided_at = ?, decided_by = ? "
               "WHERE route_id = ? AND status = 'PENDING'", (now_iso(), actor, route_id))
    notify(db, route["shipper_user_id"], "ASSIGNMENT", "Tuyến đã bị hủy", f"Tuyến #{route_id} đã bị hủy. Lý do: {reason}")
    audit.record(db, actor, "ROUTE_CANCELLED", "route", route_id,
                 f"{reason} ({len(released)} đơn trả về chờ phân công)")
    after_commit_sync(db, route_id)
    return route


def cancel_route(db: ExtDB, user: Dict[str, Any], route_id: int, reason: str) -> Dict[str, Any]:
    with db.tx():
        cancel_route_in_tx(db, route_id, user["user_id"], reason)
    return get_route(db, route_id)


_TRAIL_LIMIT = 40


def simplify_linestring(geom: Optional[Dict[str, Any]], tol: float = 2e-5) -> Optional[Dict[str, Any]]:
    if not geom or geom.get("type") != "LineString" or len(geom.get("coordinates") or []) <= 2:
        return geom
    pts = geom["coordinates"]
    keep = {0, len(pts) - 1}
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a][:2], pts[b][:2]
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        best, idx = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i][:2]
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2)) if l2 else 0.0
            d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if d > best:
                best, idx = d, i
        if best > tol:
            keep.add(idx)
            stack += [(a, idx), (idx, b)]
    return {**geom, "coordinates": [pts[i] for i in sorted(keep)]}


_ROUTE_SQL = ("SELECT r.*, s.vehicle_id, s.user_id AS shipper_user_id, u.full_name AS shipper_name, v.vehicle_type FROM routes r "
              "JOIN shippers s ON s.shipper_id = r.shipper_id JOIN users u ON u.user_id = s.user_id "
              "LEFT JOIN vehicles v ON v.assigned_shipper_id = r.shipper_id ")
_STOP_SQL = ("SELECT rs.route_id, rs.seq, rs.status, rs.completed_at, rs.arrived_at, rs.delivered_distance_m, rs.pickup_id, rs.via_done_at, o.order_id, "
             "o.order_code, o.delivery_address, o.route_choice, o.lat, o.lng, o.ready_at, o.deadline, o.service_s, "
             "o.delivery_code IS NOT NULL AS needs_code, o.note, o.recipient_name, o.recipient_phone, u.full_name AS sender_name, "
             "u.phone AS sender_phone, (SELECT json_group_array(json_object('item_name', d.item_name, 'quantity', d.quantity, "
             "'weight_kg', d.weight_kg)) FROM order_details d WHERE d.order_id = o.order_id) AS items "
             "FROM route_stops rs JOIN orders o ON o.order_id = rs.order_id JOIN customers c ON c.customer_id = o.customer_id "
             "JOIN users u ON u.user_id = c.user_id ")
_ALERT_SQL = "SELECT route_id, alert_id, order_id, level, eta_min, slack_min, created_at FROM delay_alerts "
_LIVE_KEYS = ("status", "last_location", "last_timestamp", "current_eta_min", "remaining_distance_km", "delay_risk",
              "eta_source", "eta_to_last_stop_min", "remaining_total_distance_km", "stop_etas")


def _stop_row(row: Dict[str, Any]) -> Dict[str, Any]:
    row["route_choice"] = json.loads(row["route_choice"]) if row["route_choice"] else None
    row["items"] = json.loads(row["items"])
    return row


def _without_route_id(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    for row in rows:
        row.pop("route_id", None)
        if "needs_code" in row:
            row["needs_code"] = bool(row["needs_code"]) and config.DELIVERY_CODE
    return rows


def _attach_live(r: Dict[str, Any], with_trail: bool, trail_of) -> None:
    if not r["trip_id"]:
        return
    trip = legacy.get_trip_fields(r["trip_id"], (*_LIVE_KEYS, "eta_stale", "remaining_geometry"))
    if not trip:
        return
    r["live"] = {k: trip[k] for k in _LIVE_KEYS}
    r["live"]["eta_stale"] = bool(trip["eta_stale"])
    if trip["stop_etas"]:
        etas = r["live"]["stop_etas"] = trip_etas(trip, r["stops"])
        if r["live"]["eta_to_last_stop_min"] is not None:
            r["live"]["eta_to_last_stop_min"] = round(r["live"]["eta_to_last_stop_min"] + etas[-1]["eta_min"]
                                                      - trip["stop_etas"][-1]["eta_min"], 1)
        if real := next_order_eta(etas):
            r["live"].update(current_eta_min=real["eta_min"], remaining_distance_km=real["distance_km"], delay_risk=real["delay_risk"])
        r["live"]["stop_etas"] = [e for e in etas if not e["order_id"].startswith(VIA)]
    if with_trail:
        r["live"]["remaining_geometry"] = simplify_linestring(trip["remaining_geometry"])
        r["live"]["trail"] = trail_of(r["route_id"])


def _attach_gps_status(db: ExtDB, routes: List[Dict[str, Any]]) -> None:
    running = [r for r in routes if r["status"] == "IN_PROGRESS"]
    last = {}
    if running:
        ids = tuple(r["route_id"] for r in running)
        last = {x["route_id"]: x["at"] for x in db.all(
            "SELECT route_id, MAX(created_at) AS at FROM gps_locations "
            f"WHERE route_id IN ({','.join('?' * len(ids))}) GROUP BY route_id", ids)}
    now = legacy.parse_timestamp(now_iso())
    for r in routes:
        since = last.get(r["route_id"]) or r["started_at"] if r["status"] == "IN_PROGRESS" else None
        silent = (now - legacy.parse_timestamp(since)).total_seconds() / 60 if since else None
        r["gps_silent_min"] = None if silent is None else round(max(0.0, silent), 1)
        r["gps_lost"] = silent is not None and silent > config.GPS_LOST_AFTER_MIN


def _attach_pickups(db: ExtDB, routes: List[Dict[str, Any]]) -> None:
    by_route: Dict[int, List[Dict[str, Any]]] = {r["route_id"]: [] for r in routes}
    ids = tuple(by_route)
    for p in db.all("SELECT route_id, pickup_id, from_route_id, lat, lng, confirmed_at, address FROM pickups "
                    f"WHERE route_id IN ({','.join('?' * len(ids))}) AND (confirmed_at IS NOT NULL OR EXISTS (SELECT 1 FROM route_stops rs "
                    "WHERE rs.pickup_id = pickups.pickup_id AND rs.status = 'PENDING')) ORDER BY pickup_id", ids):
        by_route[p.pop("route_id")].append(p)
    for r in routes:
        r["pickups"] = by_route[r["route_id"]]


def _answer_left_s(r: Dict[str, Any]) -> Optional[int]:
    if (not config.AUTO_DISPATCH or config.ANSWER_MIN <= 0 or r["status"] != "PLANNED" or r["created_by"] is not None
            or not any(p["from_route_id"] is None for p in r["pickups"])):
        return None
    waited = (datetime.now(timezone.utc) - legacy.parse_timestamp(r["created_at"])).total_seconds()
    return max(0, round(config.ANSWER_MIN * 60 - waited))


def get_route(db: ExtDB, route_id: int, with_live: bool = True, with_trail: bool = False) -> Dict[str, Any]:
    r = db.one(_ROUTE_SQL + "WHERE r.route_id = ?", (route_id,))
    if not r:
        raise ExtError(404, "Không tìm thấy tuyến")
    r["stops"] = [_stop_row(s) for s in _without_route_id(db.all(_STOP_SQL + "WHERE rs.route_id = ? ORDER BY rs.seq", (route_id,)))]
    _attach_pickups(db, [r])
    r["answer_left_s"] = _answer_left_s(r)
    if with_live:
        _attach_gps_status(db, [r])
        _attach_live(r, with_trail, lambda rid: db.all(
            "SELECT lat, lng, recorded_at FROM gps_locations WHERE route_id = ? "
            "ORDER BY gps_id DESC LIMIT ?", (rid, _TRAIL_LIMIT))[::-1])
    r["open_alerts"] = _without_route_id(db.all(_ALERT_SQL + "WHERE route_id = ? AND status = 'OPEN' ORDER BY alert_id",
                                                (route_id,)))
    return r


def list_routes(db: ExtDB, user: Dict[str, Any]) -> List[Dict[str, Any]]:
    if user["role"] == "shipper":
        rows = db.all("SELECT r.route_id FROM routes r JOIN shippers s ON s.shipper_id = r.shipper_id "
                      "WHERE s.user_id = ? ORDER BY r.route_id DESC", (user["user_id"],))
    else:
        rows = db.all("SELECT route_id FROM routes ORDER BY route_id DESC")
    return [get_route(db, r["route_id"]) for r in rows]


def eta_history(db: ExtDB, route_id: int) -> List[Dict[str, Any]]:
    if not db.one("SELECT 1 FROM routes WHERE route_id = ?", (route_id,)):
        raise ExtError(404, "Không tìm thấy tuyến")
    rows = db.all(
        "SELECT e.eta_id, e.order_id, o.order_code, e.eta_min, e.remaining_km, e.delay_risk, e.source, "
        "e.confidence, e.recorded_at FROM eta_logs e LEFT JOIN orders o ON o.order_id = e.order_id "
        "WHERE e.route_id = ? ORDER BY e.eta_id", (route_id,))
    return sorted(rows, key=lambda r: legacy.parse_timestamp(r["recorded_at"]))


def visible_trips(db: ExtDB, user: Dict[str, Any], trips: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if user["role"] in ("admin", "manager"):
        return trips
    hidden = {r["trip_id"] for r in db.all("SELECT r.trip_id FROM routes r JOIN shippers s ON s.shipper_id = r.shipper_id "
                                           "WHERE s.user_id != ?", (user["user_id"],))}
    return [t for t in trips if t["trip_id"] not in hidden]


def check_trip_access(db: ExtDB, user: Dict[str, Any], trip_id: str) -> None:
    if not visible_trips(db, user, [{"trip_id": trip_id}]):
        raise ExtError(403, "Bạn không có quyền xem chuyến này")


def owned_route(db: ExtDB, user: Dict[str, Any], route_id: int) -> Dict[str, Any]:
    r = get_route(db, route_id, with_live=False)
    if r["shipper_user_id"] != user["user_id"]:
        raise ExtError(403, "Tuyến này không thuộc về bạn")
    return r


def start_route(db: ExtDB, user: Dict[str, Any], route_id: int) -> Dict[str, Any]:
    with db.tx():
        r = owned_route(db, user, route_id)
        if r["status"] != "PLANNED":
            raise ExtError(409, "Tuyến không ở trạng thái chờ bắt đầu")
        if running := db.one("SELECT route_id FROM routes WHERE shipper_id = ? AND status = 'IN_PROGRESS'", (r["shipper_id"],)):
            raise ExtError(409, f"Hãy giao xong tuyến #{running['route_id']} trước khi bắt đầu lượt này")
        vehicle = _check_vehicle(db, r["shipper_id"])
        db.execute("UPDATE routes SET status = 'IN_PROGRESS', started_at = ?, used_plate = ?, used_vehicle_type = ?, used_capacity_kg = ? "
                   "WHERE route_id = ?", (now_iso(), vehicle["plate_number"], vehicle["vehicle_type"], vehicle["capacity_kg"], route_id))
        for s in r["stops"]:
            if s["status"] == "PENDING":
                set_order_status(db, s["order_id"], "IN_DELIVERY", user["user_id"], "Shipper bắt đầu giao")
                _notify_started(db, r, s)
    return get_route(db, route_id)


def finish_route_if_done(db: ExtDB, route_id: int, shipper_id: int) -> None:
    if has_open_stops(db, route_id):
        return
    db.execute("UPDATE routes SET status = 'COMPLETED', completed_at = ? WHERE route_id = ? AND status = 'IN_PROGRESS'",
               (now_iso(), route_id))
    free_shipper_if_idle(db, shipper_id)


FAIL_OPENS_EXCEPTION = ("WRONG_ADDRESS", "CUSTOMER_UNAVAILABLE")


def fail_stop(db: ExtDB, user: Dict[str, Any], route_id: int, order_id: int, reason: Optional[str],
              reason_code: Optional[str] = None) -> Dict[str, Any]:
    if reason_code:
        reason = FAIL_REASONS[reason_code] + (f": {reason}" if reason else "")
    with db.tx():
        route = owned_route(db, user, route_id)
        if route["status"] != "IN_PROGRESS":
            raise ExtError(409, "Tuyến chưa bắt đầu hoặc đã kết thúc")
        stop = next((s for s in route["stops"] if s["order_id"] == order_id), None)
        if not stop or stop["status"] != "PENDING":
            raise ExtError(409, "Điểm giao không còn ở trạng thái chờ giao")
        db.execute("UPDATE route_stops SET status = 'FAILED', completed_at = ? WHERE route_id = ? AND order_id = ?",
                   (now_iso(), route_id, order_id))
        set_order_status(db, order_id, "FAILED", user["user_id"], reason, reason_code)
        resolve_alerts(db, order_id)
        after_commit_sync(db, route_id)
        if reason_code in FAIL_OPENS_EXCEPTION:
            db.execute("INSERT INTO exceptions(route_id, order_id, category, note, created_by, created_at) "
                       "SELECT ?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM exceptions WHERE route_id = ? AND order_id = ? "
                       "AND category = ? AND status = 'OPEN')",
                       (route_id, order_id, reason_code, reason, user["user_id"], now_iso(), route_id, order_id, reason_code))
        text = f"Đơn {stop['order_code']} giao thất bại. Lý do: {reason}"
        notify_staff(db, "DELIVERY_FAILED", "Giao hàng thất bại", text, order_id)
        notify(db, order_customer_user(db, order_id), "DELIVERY_FAILED", "Giao hàng thất bại", text, order_id)
        finish_route_if_done(db, route_id, route["shipper_id"])
    return get_route(db, route_id)


def _check_delivery_code(db: ExtDB, order_id: int, code: Optional[str], no_code_reason: Optional[str]) -> Optional[int]:
    expected = db.one("SELECT delivery_code FROM orders WHERE order_id = ?", (order_id,))["delivery_code"]
    if not config.DELIVERY_CODE or expected is None:
        return None
    if code:
        code_limiter.check(f"code:{order_id}")
        if not hmac.compare_digest(code.strip().encode(), expected.encode()):
            raise ExtError(422, "Mã nhận hàng không đúng, hãy hỏi lại khách")
        return 1
    if not (no_code_reason or "").strip():
        raise ExtError(422, "Cần mã nhận hàng 4 số của khách, hoặc ghi lý do không lấy được mã")
    return 0


def confirm_pickup(db: ExtDB, user: Dict[str, Any], route_id: int, pickup_id: int) -> Dict[str, Any]:
    with db.tx():
        route = owned_route(db, user, route_id)
        if route["status"] != "IN_PROGRESS":
            raise ExtError(409, "Tuyến chưa bắt đầu hoặc đã kết thúc")
        if not any(s["pickup_id"] == pickup_id and s["status"] == "PENDING" for s in route["stops"]):
            raise ExtError(409, "Đơn của điểm lấy hàng này không còn trong tuyến")
        if db.execute("UPDATE pickups SET confirmed_at = ? WHERE pickup_id = ? AND route_id = ? AND confirmed_at IS NULL",
                      (now_iso(), pickup_id, route_id)).rowcount != 1:
            raise ExtError(409, "Điểm lấy hàng không tồn tại hoặc đã xác nhận")
        audit.record(db, user["user_id"], "PICKUP_CONFIRMED", "route", route_id)
        for s in route["stops"]:
            if s["pickup_id"] == pickup_id and s["status"] == "PENDING":
                notify(db, order_customer_user(db, s["order_id"]), "STATUS_UPDATE", "Đã lấy hàng",
                       f"Shipper đã lấy hàng đơn {s['order_code']} và đang đi giao.{_code_reminder(db, s['order_id'])}", s["order_id"])
        _look_for_waiting(db)
        after_commit_sync(db, route_id)
    return get_route(db, route_id)


def deliver_stop(db: ExtDB, user: Dict[str, Any], route_id: int, order_id: int, code: Optional[str] = None,
                 no_code_reason: Optional[str] = None) -> Dict[str, Any]:
    with db.tx():
        route = owned_route(db, user, route_id)
        if route["status"] != "IN_PROGRESS":
            raise ExtError(409, "Tuyến chưa bắt đầu hoặc đã kết thúc")
        stop = next((s for s in route["stops"] if s["order_id"] == order_id), None)
        if not stop or stop["status"] != "PENDING":
            raise ExtError(409, "Điểm giao không còn ở trạng thái chờ giao")
        if any(p["pickup_id"] == stop["pickup_id"] and not p["confirmed_at"] for p in route["pickups"]):
            raise ExtError(409, "Chưa lấy hàng của đơn này: hãy tới điểm lấy và bấm 'Đã lấy hàng' trước")
        verified = _check_delivery_code(db, order_id, code, no_code_reason)
        last = db.one("SELECT lat, lng FROM gps_locations WHERE route_id = ? ORDER BY gps_id DESC LIMIT 1", (route_id,))
        dist_m = None
        if last:
            dist_m = round(haversine_km(last["lat"], last["lng"], stop["lat"], stop["lng"]) * 1000, 1)
        note = "Shipper xác nhận đã giao"
        if not stop["arrived_at"]:
            where = f"cách vị trí GPS cuối ~{dist_m:.0f} m" if dist_m is not None else "chưa có GPS"
            note += f" (chưa ghi nhận tới điểm qua GPS; {where})"
        if verified is not None:
            note += "; khách đọc đúng mã" if verified else f"; không có mã nhận hàng: {no_code_reason.strip()}"
        at = now_iso()
        db.execute("UPDATE route_stops SET status = 'COMPLETED', completed_at = ?, delivered_distance_m = ?, "
                   "code_verified = ? WHERE route_id = ? AND order_id = ?", (at, dist_m, verified, route_id, order_id))
        set_order_status(db, order_id, "DELIVERED", user["user_id"], note)
        resolve_alerts(db, order_id)
        after_commit_sync(db, route_id)
        notify(db, order_customer_user(db, order_id), "STATUS_UPDATE", "Giao hàng thành công",
               f"Đơn {stop['order_code']} đã được giao thành công.", order_id)
        finish_route_if_done(db, route_id, route["shipper_id"])
    return get_route(db, route_id)


def check_not_previously_in_route(route: Dict[str, Any], order_id: int) -> None:
    if any(s["order_id"] == order_id for s in route["stops"]):
        raise ExtError(409, "Đơn đã từng nằm trong tuyến này; hãy giao lại bằng một tuyến khác")


def add_order_to_route(db: ExtDB, user: Dict[str, Any], route_id: int, order_id: int) -> Dict[str, Any]:
    with db.tx():
        route = get_route(db, route_id, with_live=False)
        if route["status"] not in ("PLANNED", "IN_PROGRESS"):
            raise ExtError(409, "Tuyến đã kết thúc hoặc đã huỷ, không thể thêm đơn")
        order = db.one("SELECT * FROM orders WHERE order_id = ?", (order_id,))
        if not order:
            raise ExtError(404, "Không tìm thấy đơn")
        if order["status"] != "CONFIRMED":
            raise ExtError(409, f"Đơn {order['order_code']} không ở trạng thái 'Đã xác nhận' (có thể đã được gán tuyến khác)")
        refuse_waiting_for_pickup(db, order)
        check_not_previously_in_route(route, order_id)
        _check_vehicle(db, route["shipper_id"])
        existing_order_ids = [s["order_id"] for s in route["stops"] if s["status"] == "PENDING"]
        if sum(s["status"] != "CANCELLED" for s in route["stops"]) >= legacy.max_stops_per_trip():
            raise ExtError(422, f"Một tuyến tối đa {legacy.max_stops_per_trip()} điểm")
        _check_capacity(db, route["shipper_id"], existing_order_ids + [order_id])
        _check_restricted_zones(db, route["shipper_id"], {"lat": route["depot_lat"], "lng": route["depot_lng"]}, [order])
        next_seq = max((s["seq"] for s in route["stops"]), default=0) + 1
        db.execute("INSERT INTO route_stops(route_id, order_id, seq) VALUES (?,?,?)", (route_id, order_id, next_seq))
        set_order_status(db, order_id, "ASSIGNED", user["user_id"], f"Thêm vào tuyến #{route_id} đang chạy")
        start_delivery_if_running(db, route, order, user["user_id"])
        after_commit_sync(db, route_id)
        audit.record(db, user["user_id"], "ORDER_ADDED_TO_ROUTE", "route", route_id, f"Thêm đơn {order['order_code']}")

    if route["status"] == "IN_PROGRESS":
        from logistics.features.delivery_routes import reopt_service
        try:
            reopt_service.evaluate_and_maybe_suggest(db, get_route(db, route_id, with_live=False),
                                                     forced_trigger="new_order")
        except Exception:
            logger.exception("Đánh giá tính lại tuyến sau khi thêm đơn mới thất bại (tuyến %s)", route_id)
    return get_route(db, route_id)


def monitor(db: ExtDB) -> List[Dict[str, Any]]:
    routes = db.all(_ROUTE_SQL + "WHERE r.status IN ('PLANNED','IN_PROGRESS') ORDER BY r.route_id DESC")
    if not routes:
        return []
    ids = tuple(r["route_id"] for r in routes)
    in_ids = f"IN ({','.join('?' * len(ids))})"
    stops: Dict[int, List[Dict[str, Any]]] = {i: [] for i in ids}
    for row in db.all(_STOP_SQL + f"WHERE rs.route_id {in_ids} ORDER BY rs.route_id, rs.seq", ids):
        stops[row.pop("route_id")].append(_stop_row(row))
    alerts: Dict[int, List[Dict[str, Any]]] = {i: [] for i in ids}
    for row in db.all(_ALERT_SQL + f"WHERE route_id {in_ids} AND status = 'OPEN' ORDER BY alert_id", ids):
        alerts[row.pop("route_id")].append(row)
    trails: Dict[int, List[Dict[str, Any]]] = {i: [] for i in ids}
    for row in db.all(
            "SELECT route_id, lat, lng, recorded_at FROM (SELECT route_id, gps_id, lat, lng, recorded_at, "
            "ROW_NUMBER() OVER (PARTITION BY route_id ORDER BY gps_id DESC) AS rn FROM gps_locations "
            f"WHERE route_id {in_ids}) WHERE rn <= ? ORDER BY route_id, gps_id", (*ids, _TRAIL_LIMIT)):
        trails[row.pop("route_id")].append(row)
    for r in routes:
        r["stops"] = stops[r["route_id"]]
        _attach_live(r, True, trails.__getitem__)
        r["open_alerts"] = alerts[r["route_id"]]
    _attach_gps_status(db, routes)
    _attach_pickups(db, routes)
    return routes
