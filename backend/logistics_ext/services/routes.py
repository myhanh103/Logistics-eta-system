"""Tuyến nhiều điểm: phân công, bắt đầu giao, báo thất bại, theo dõi."""

import logging
import secrets
from typing import Any, Dict, List, Optional

from ..adapters import legacy_eta as legacy
from ..core.db import ExtDB, now_iso
from ..core.errors import ExtError
from . import audit
from .alerts import resolve_alerts
from .lifecycle import set_order_status
from .notifications import notify, notify_staff, order_customer_user
from .zones import find_violations

logger = logging.getLogger("logistics_ext")


def _check_capacity(db: ExtDB, shipper_id: int, order_ids: List[int]) -> None:
    """P2 (audit 12/2026): chặn gán cho shipper nhiều đơn vượt tải trọng xe.

    multistop_optimizer (backend/src, code gốc) không có ràng buộc tải trọng — không sửa trực
    tiếp theo dặn dò "code gốc không đụng vào trừ khi xác nhận". Thay vào đó kiểm tra ở lớp
    nghiệp vụ TRƯỚC khi gọi optimizer: nếu shipper có xe thật (Fleet management, vehicles.
    capacity_kg) đang gán, tổng khối lượng các đơn trong order_details không được vượt tải
    trọng xe đó. Không có xe gán hoặc xe không khai tải trọng (capacity_kg NULL) thì bỏ qua
    (không đủ dữ liệu để kiểm tra, giữ hành vi cũ).
    """
    vehicle = db.one("SELECT capacity_kg, plate_number FROM vehicles WHERE assigned_shipper_id = ?", (shipper_id,))
    if not vehicle or vehicle["capacity_kg"] is None:
        return
    placeholders = ",".join("?" * len(order_ids))
    total = db.one(
        f"SELECT COALESCE(SUM(weight_kg), 0) AS total_kg FROM order_details WHERE order_id IN ({placeholders})",
        tuple(order_ids),
    )["total_kg"]
    if total > vehicle["capacity_kg"] + 1e-9:
        raise ExtError(
            422,
            f"Tổng khối lượng đơn ({total:g} kg) vượt tải trọng xe {vehicle['plate_number']} "
            f"({vehicle['capacity_kg']:g} kg)",
        )


def _check_restricted_zones(db: ExtDB, shipper_id: int, depot: Dict[str, float], orders: List[Dict[str, Any]]) -> None:
    """"Chọn tuyến theo biển báo" (audit 12/2026): chặn gán tuyến có điểm (kho hoặc điểm giao)
    nằm trong khu vực cấm/giới hạn đối với loại xe đang gán cho shipper (xem services/zones.py).
    Shipper chưa gán xe: bỏ qua (không biết loại xe, không đủ dữ liệu để kiểm tra)."""
    vehicle = db.one("SELECT vehicle_type FROM vehicles WHERE assigned_shipper_id = ?", (shipper_id,))
    if not vehicle:
        return
    points = [("Kho hàng", depot["lat"], depot["lng"])]
    points += [(o["order_code"], o["lat"], o["lng"]) for o in orders]
    violations = find_violations(db, vehicle["vehicle_type"], points)
    if violations:
        detail = "; ".join(f"{v['point']} nằm trong khu vực cấm '{v['zone']}'" for v in violations)
        raise ExtError(422, f"Xe loại {vehicle['vehicle_type']} không được vào một số điểm của tuyến: {detail}")


_TEMP_SEQ_BASE = 10_000  # đủ lớn để không trùng seq thật (tối đa MAX_OPTIMIZE_STOPS điểm)


def apply_stop_sequence(db: ExtDB, route_id: int, order_codes: List[str]) -> None:
    """Áp một thứ tự mới cho các điểm CÒN CHỜ GIAO của một tuyến — dùng chung cho: duyệt đề xuất
    tính lại tuyến (reopt.decide_suggestion), thêm đơn mới giữa chừng khi có vị trí chèn tốt hơn
    cuối danh sách (add_order_to_route), và áp dụng kết quả what-if simulation
    (simulation.apply_simulation). Đổi CẢ HAI nơi lưu thứ tự: route_stops (DB mở rộng, để hiển
    thị) VÀ trip["stops"] của hệ thống ETA cũ (để process_gps_ping tự động đánh dấu đã giao đúng
    điểm kế tiếp) — xem adapters/legacy_eta.reorder_trip_stops để biết vì sao bước thứ hai này
    cần thiết (lỗ hổng đã có từ trước, vá chung trong PR này).

    Phải gọi BÊN TRONG db.tx() của hàm gọi (không tự mở transaction, giống set_order_status).
    Nếu tập điểm CHỜ GIAO hiện tại không khớp order_codes (dữ liệu đã đổi kể từ khi tính toán thứ
    tự này — vd. một điểm vừa được GPS tự đánh dấu hoàn thành), raise 409 thay vì áp một thứ tự
    đã lỗi thời."""
    rows = db.all("SELECT rs.stop_id, rs.seq, rs.status, o.order_code FROM route_stops rs "
                  "JOIN orders o ON o.order_id = rs.order_id WHERE rs.route_id = ?", (route_id,))
    pending_by_code = {r["order_code"]: r["stop_id"] for r in rows if r["status"] == "PENDING"}
    if sorted(pending_by_code) != sorted(order_codes):
        raise ExtError(409, "Các điểm đang chờ giao của tuyến đã thay đổi; không áp dụng được thứ tự này")
    locked_seqs = [r["seq"] for r in rows if r["status"] != "PENDING"]
    offset = max(locked_seqs) if locked_seqs else 0
    # hai giai đoạn để không vi phạm UNIQUE(route_id, seq) khi hoán đổi thứ tự
    for i, code in enumerate(order_codes):
        db.execute("UPDATE route_stops SET seq = ? WHERE stop_id = ?", (_TEMP_SEQ_BASE + i, pending_by_code[code]))
    for i, code in enumerate(order_codes):
        db.execute("UPDATE route_stops SET seq = ? WHERE stop_id = ?", (offset + i + 1, pending_by_code[code]))
    trip_id = db.one("SELECT trip_id FROM routes WHERE route_id = ?", (route_id,))["trip_id"]
    legacy.reorder_trip_stops(trip_id, order_codes)


def create_route(db: ExtDB, staff_user_id: int, *, shipper_id: int, order_ids: List[int],
                 depot: Dict[str, float], optimize: bool) -> Dict[str, Any]:
    if not order_ids:
        raise ExtError(422, "Cần ít nhất một đơn")
    if len(set(order_ids)) != len(order_ids):
        raise ExtError(422, "Danh sách đơn bị trùng")
    if len(order_ids) > legacy.max_stops_per_trip():
        raise ExtError(422, f"Một tuyến tối đa {legacy.max_stops_per_trip()} điểm")

    shipper = db.one("SELECT s.*, u.full_name FROM shippers s JOIN users u ON u.user_id = s.user_id "
                     "WHERE s.shipper_id = ?", (shipper_id,))
    if not shipper:
        raise ExtError(404, "Không tìm thấy shipper")
    if shipper["status"] != "AVAILABLE":
        raise ExtError(409, "Shipper đang bận với tuyến khác")
    orders = []
    for oid in order_ids:
        o = db.one("SELECT * FROM orders WHERE order_id = ?", (oid,))
        if not o:
            raise ExtError(404, f"Không tìm thấy đơn {oid}")
        if o["status"] != "CONFIRMED":
            raise ExtError(409, f"Đơn {o['order_code']} chưa ở trạng thái 'Đã xác nhận'")
        orders.append(o)
    _check_capacity(db, shipper_id, order_ids)
    _check_restricted_zones(db, shipper_id, depot, orders)

    optimized = False
    if optimize:
        seq = legacy.optimize_sequence(depot, orders)
        if seq and sorted(seq) == sorted(o["order_code"] for o in orders):
            by_code = {o["order_code"]: o for o in orders}
            orders = [by_code[c] for c in seq]
            optimized = True

    # Chuyến trong hệ thống ETA cũ: dùng hàm công khai (OSRM tính đường dự kiến, lỗi thì dùng đường thẳng)
    trip_stops = [{"order_id": o["order_code"], "lat": o["lat"], "lng": o["lng"], "deadline": o["deadline"]} for o in orders]
    route_id: Optional[int] = None
    trip_id: Optional[str] = None
    try:
        with db.tx():
            ts = now_iso()
            cur = db.execute(
                "INSERT INTO routes(shipper_id, depot_lat, depot_lng, optimized, created_by, created_at) VALUES (?,?,?,?,?,?)",
                (shipper_id, depot["lat"], depot["lng"], 1 if optimized else 0, staff_user_id, ts))
            route_id = cur.lastrowid
            trip_id = f"RT-{route_id}-{secrets.token_hex(3)}"  # hậu tố ngẫu nhiên: không đụng chuyến cũ nếu DB bị xóa
            legacy.create_trip(trip_id, shipper["vehicle_id"], depot, trip_stops)
            db.execute("UPDATE routes SET trip_id = ? WHERE route_id = ?", (trip_id, route_id))
            for seq_no, o in enumerate(orders, start=1):
                db.execute("INSERT INTO route_stops(route_id, order_id, seq) VALUES (?,?,?)", (route_id, o["order_id"], seq_no))
                set_order_status(db, o["order_id"], "ASSIGNED", staff_user_id, f"Phân công cho {shipper['full_name']}")
            db.execute("UPDATE shippers SET status = 'BUSY' WHERE shipper_id = ?", (shipper_id,))
            notify(db, shipper["user_id"], "ASSIGNMENT", "Bạn được phân công tuyến mới",
                    f"Tuyến #{route_id} gồm {len(orders)} điểm giao.")
            audit.record(db, staff_user_id, "ROUTE_CREATED", "route", route_id,
                        f"Gán cho {shipper['full_name']} ({len(orders)} điểm, optimize={optimize})")
    except BaseException:
        if trip_id:  # không để chuyến mồ côi trong hệ thống ETA cũ
            legacy.delete_trip(trip_id)
        raise
    return get_route(db, route_id)


def get_route(db: ExtDB, route_id: int, with_live: bool = True) -> Dict[str, Any]:
    r = db.one("SELECT r.*, s.vehicle_id, s.user_id AS shipper_user_id, u.full_name AS shipper_name FROM routes r "
               "JOIN shippers s ON s.shipper_id = r.shipper_id JOIN users u ON u.user_id = s.user_id "
               "WHERE r.route_id = ?", (route_id,))
    if not r:
        raise ExtError(404, "Không tìm thấy tuyến")
    r["stops"] = db.all(
        "SELECT rs.seq, rs.status, rs.completed_at, o.order_id, o.order_code, o.delivery_address, o.lat, o.lng, o.deadline "
        "FROM route_stops rs JOIN orders o ON o.order_id = rs.order_id WHERE rs.route_id = ? ORDER BY rs.seq", (route_id,))
    if with_live and r["trip_id"]:
        trip = legacy.get_trip(r["trip_id"])
        if trip:
            r["live"] = {k: trip.get(k) for k in ("status", "last_location", "last_timestamp", "current_eta_min",
                                                 "remaining_distance_km", "delay_risk", "eta_source", "eta_to_last_stop_min")}
    r["open_alerts"] = db.all("SELECT alert_id, order_id, level, eta_min, slack_min, created_at FROM delay_alerts "
                              "WHERE route_id = ? AND status = 'OPEN'", (route_id,))
    return r


def list_routes(db: ExtDB, user: Dict[str, Any]) -> List[Dict[str, Any]]:
    if user["role"] == "shipper":
        rows = db.all("SELECT r.route_id FROM routes r JOIN shippers s ON s.shipper_id = r.shipper_id "
                      "WHERE s.user_id = ? ORDER BY r.route_id DESC", (user["user_id"],))
    else:
        rows = db.all("SELECT route_id FROM routes ORDER BY route_id DESC")
    return [get_route(db, r["route_id"]) for r in rows]


def eta_history(db: ExtDB, route_id: int) -> List[Dict[str, Any]]:
    """eta_logs được ghi mỗi lần nhận GPS nhưng trước đây không ai đọc lại (audit 12/2026) —
    endpoint này trả về lịch sử để vẽ biểu đồ/diễn giải cho tuyến."""
    if not db.one("SELECT 1 FROM routes WHERE route_id = ?", (route_id,)):
        raise ExtError(404, "Không tìm thấy tuyến")
    return db.all(
        "SELECT e.eta_id, e.order_id, o.order_code, e.eta_min, e.remaining_km, e.delay_risk, e.source, "
        "e.confidence, e.recorded_at FROM eta_logs e LEFT JOIN orders o ON o.order_id = e.order_id "
        "WHERE e.route_id = ? ORDER BY e.recorded_at", (route_id,))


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
        db.execute("UPDATE routes SET status = 'IN_PROGRESS', started_at = ? WHERE route_id = ?", (now_iso(), route_id))
        for s in r["stops"]:
            if s["status"] == "PENDING":
                set_order_status(db, s["order_id"], "IN_DELIVERY", user["user_id"], "Shipper bắt đầu giao")
                notify(db, order_customer_user(db, s["order_id"]), "STATUS_UPDATE", "Đơn hàng đang được giao",
                        f"Đơn {s['order_code']} đang trên đường giao đến bạn.", s["order_id"])
    return get_route(db, route_id)


def finish_route_if_done(db: ExtDB, route_id: int, shipper_id: int) -> None:
    if db.one("SELECT 1 FROM route_stops WHERE route_id = ? AND status = 'PENDING'", (route_id,)):
        return
    db.execute("UPDATE routes SET status = 'COMPLETED', completed_at = ? WHERE route_id = ? AND status = 'IN_PROGRESS'",
               (now_iso(), route_id))
    db.execute("UPDATE shippers SET status = 'AVAILABLE' WHERE shipper_id = ?", (shipper_id,))


def fail_stop(db: ExtDB, user: Dict[str, Any], route_id: int, order_id: int, reason: str) -> Dict[str, Any]:
    with db.tx():
        route = owned_route(db, user, route_id)
        if route["status"] != "IN_PROGRESS":
            raise ExtError(409, "Tuyến chưa bắt đầu hoặc đã kết thúc")
        stop = next((s for s in route["stops"] if s["order_id"] == order_id), None)
        if not stop or stop["status"] != "PENDING":
            raise ExtError(409, "Điểm giao không còn ở trạng thái chờ giao")
        db.execute("UPDATE route_stops SET status = 'FAILED', completed_at = ? WHERE route_id = ? AND order_id = ?",
                   (now_iso(), route_id, order_id))
        set_order_status(db, order_id, "FAILED", user["user_id"], reason)
        resolve_alerts(db, order_id)
        legacy.mark_trip_stop(route["trip_id"], stop["order_code"], "FAILED")
        text = f"Đơn {stop['order_code']} giao thất bại. Lý do: {reason}"
        notify_staff(db, "DELIVERY_FAILED", "Giao hàng thất bại", text, order_id)  # nhân viên
        notify(db, order_customer_user(db, order_id), "DELIVERY_FAILED", "Giao hàng thất bại", text, order_id)  # khách hàng
        finish_route_if_done(db, route_id, route["shipper_id"])
    return get_route(db, route_id)


def add_order_to_route(db: ExtDB, user: Dict[str, Any], route_id: int, order_id: int) -> Dict[str, Any]:
    """Thêm một đơn đã 'Đã xác nhận' (chưa gán tuyến nào) vào CUỐI danh sách điểm của một tuyến
    đang PLANNED/IN_PROGRESS (audit 12/2026 — trigger reopt khi có đơn mới, phần còn thiếu đã ghi
    trong PR trước). KHÔNG tự chèn vào vị trí tối ưu ở đây: luôn thêm vào cuối rồi NGAY SAU ĐÓ
    yêu cầu đánh giá tính lại tuyến (forced_trigger="new_order", xem services/reopt.py) — nếu vị
    trí cuối không tối ưu, một đề xuất PENDING sẽ xuất hiện để nhân viên duyệt, giống hệt cách xe
    hỏng/trễ/lệch tuyến hoạt động, thay vì tự ý sắp xếp lại không ai kiểm soát.

    (Để áp dụng ngay vị trí chèn tốt nhất đã tính sẵn từ một lần mô phỏng what-if, dùng
    simulation.apply_simulation(scenario="add_order") thay vì hàm này — ở đó nhân viên đã THẤY
    kết quả trước khi quyết định áp dụng, nên không cần qua bước đề xuất/duyệt riêng nữa.)"""
    route = get_route(db, route_id, with_live=False)
    if route["status"] not in ("PLANNED", "IN_PROGRESS"):
        raise ExtError(409, "Tuyến đã kết thúc hoặc đã huỷ, không thể thêm đơn")
    order = db.one("SELECT * FROM orders WHERE order_id = ?", (order_id,))
    if not order:
        raise ExtError(404, "Không tìm thấy đơn")
    if order["status"] != "CONFIRMED":
        raise ExtError(409, f"Đơn {order['order_code']} không ở trạng thái 'Đã xác nhận' (có thể đã được gán tuyến khác)")
    existing_order_ids = [s["order_id"] for s in route["stops"]]
    _check_capacity(db, route["shipper_id"], existing_order_ids + [order_id])
    _check_restricted_zones(db, route["shipper_id"], {"lat": route["depot_lat"], "lng": route["depot_lng"]}, [order])

    with db.tx():
        next_seq = max((s["seq"] for s in route["stops"]), default=0) + 1
        db.execute("INSERT INTO route_stops(route_id, order_id, seq) VALUES (?,?,?)", (route_id, order_id, next_seq))
        set_order_status(db, order_id, "ASSIGNED", user["user_id"], f"Thêm vào tuyến #{route_id} đang chạy")
        legacy.append_trip_stop(route["trip_id"], order["order_code"], order["lat"], order["lng"], order["deadline"])
        # legacy.append_trip_stop() ở trên không nằm trong transaction sqlite này (store riêng của
        # trip_state_service, không tự rollback cùng). audit.record() hiếm khi raise, nhưng nếu nó
        # (hoặc bất kỳ bước nào thêm vào sau này) raise, bù lại bằng CANCELLED để trip["stops"] cũ
        # không còn điểm "ma" khi sqlite tx rollback — cùng mẫu với simulation.apply_simulation().
        try:
            audit.record(db, user["user_id"], "ORDER_ADDED_TO_ROUTE", "route", route_id,
                        f"Thêm đơn {order['order_code']}")
        except Exception:
            legacy.mark_trip_stop(route["trip_id"], order["order_code"], "CANCELLED")
            raise

    if route["status"] == "IN_PROGRESS":
        # Nhập sau (deferred import): reopt.py cũng import routes.apply_stop_sequence ở đầu file
        # -> import vòng nếu đặt ở đầu file này. Lỗi đánh giá không chặn việc thêm đơn đã thành
        # công ở trên (giống cách exceptions.report_exception xử lý forced_trigger).
        from . import reopt as reopt_service
        try:
            reopt_service.evaluate_and_maybe_suggest(db, get_route(db, route_id, with_live=False),
                                                     forced_trigger="new_order")
        except Exception:
            logger.exception("Đánh giá tính lại tuyến sau khi thêm đơn mới thất bại (tuyến %s)", route_id)
    return get_route(db, route_id)


def monitor(db: ExtDB) -> List[Dict[str, Any]]:
    rows = db.all("SELECT route_id FROM routes WHERE status IN ('PLANNED','IN_PROGRESS') ORDER BY route_id DESC")
    return [get_route(db, r["route_id"]) for r in rows]
