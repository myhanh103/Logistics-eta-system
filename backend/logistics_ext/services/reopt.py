"""Nối delay_risk_detector + multistop_optimizer.replan (backend/src) vào hệ thống sống.

Audit (12/2026) phát hiện backend/src/delay_risk_detector.py và multistop_optimizer.replan đã
viết và test kỹ nhưng KHÔNG được gọi từ app/ hay logistics_ext/ ở đâu cả — "cảnh báo nguy cơ trễ
hạn" và "tính lại tuyến khi có sự cố" (hai mục tiêu cốt lõi của đề tài) vì vậy chưa thật sự hoạt
động, dù giao diện vẫn hiển thị delay_risk đơn giản của hệ thống ETA cũ.

Module này gọi lại hai hàm đó sau mỗi lần nhận GPS của một tuyến nhiều điểm đang chạy:
  1. Dựng lại ETA cho MỌI điểm còn lại (không chỉ điểm kế tiếp như hệ thống cũ) bằng ma trận
     OSRM mới nhất tính từ vị trí hiện tại của xe.
  2. assess() phân loại rủi ro trễ từng đơn; decide_reoptimization() xét điều kiện có nên tính
     lại thứ tự hay không (đã trễ / sắp trễ, đủ điểm để đảo, đã đủ lâu kể từ lần tính lại trước).
  3. Nếu được phép: multistop_optimizer.replan() tìm thứ tự tốt hơn (giữ nguyên điểm kế tiếp vì
     xe đã hướng tới đó — locked_first). Thứ tự mới KHÔNG tự động áp dụng — chỉ lưu thành một đề
     xuất (reopt_suggestions) và báo nhân viên; nhân viên/quản trị duyệt mới đổi route_stops.seq
     thật (xem api/reopt.py). Đây là lựa chọn có chủ đích: đổi tuyến đang chạy mà không có người
     kiểm soát là rủi ro vận hành, không phải giới hạn kỹ thuật.

Off_route (lệch tuyến theo GPS) ĐÃ nối (xem _compute_off_route_m dưới): khoảng cách từ GPS hiện
tại đến đoạn [điểm đã giao gần nhất (hoặc kho nếu chưa giao điểm nào) -> điểm đang tới], tính
bằng distance_to_segment_m của backend/src/trip_tracker.py (code gốc, chỉ import, không sửa) để
nhất quán với hệ thống theo dõi 1 điểm cũ. Ngưỡng ở config.REOPT_OFF_ROUTE_M.

Ngoài trigger tự động (late/at_risk/off_route sau mỗi lần nhận GPS), module này còn hỗ trợ đánh
giá THỦ CÔNG qua forced_trigger (gọi từ services/exceptions.py khi báo xe hỏng, hoặc khi thêm đơn
vào tuyến đang chạy): bỏ qua điều kiện late/at_risk/off_route/đã-tính-gần-đây, chỉ còn kiểm tra
khả thi (đủ điểm để đảo, không vượt giới hạn tối ưu) — xem evaluate_and_maybe_suggest.

Lỗi OSRM không chặn luồng nhận GPS chính: bỏ qua lần đánh giá đó, ghi log, và lần GPS kế tiếp sẽ
thử lại.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from app.services.multistop_optimizer import CostConfig, GeoStop, Stop, evaluate_order, matrices_from_osrm, replan
from app.services.osrm_client import OsrmClient, OsrmConfig, OsrmError
from delay_risk_detector import AlertConfig, OrderProgress, ReoptConfig, assess, decide_reoptimization
from osm.routing.osrm_config import osrm_base_url, osrm_timeout_s
from trip_tracker import distance_to_segment_m

from ..adapters import legacy_eta as legacy
from ..core import config
from ..core.db import ExtDB, now_iso
from ..core.errors import ExtError
from . import audit
from .notifications import notify_staff
from .routes import apply_stop_sequence

logger = logging.getLogger("logistics_ext")

ALERT_CFG = AlertConfig(at_risk_buffer_s=config.REOPT_AT_RISK_BUFFER_S)
REOPT_CFG = ReoptConfig(trigger_on_at_risk=True, off_route_m=config.REOPT_OFF_ROUTE_M,
                        min_interval_s=config.REOPT_MIN_INTERVAL_S,
                        lock_next=True, max_stops=config.MAX_OPTIMIZE_STOPS)
COST_CFG = CostConfig(late_weight=3.0, time_weight=1.0, risk_margin=0.0,
                      min_improvement=config.REOPT_MIN_IMPROVEMENT_S)


def _compute_off_route_m(route: Dict[str, Any], trip: Dict[str, Any]) -> Optional[float]:
    """Khoảng cách (m) từ GPS hiện tại đến đoạn [điểm trước đó -> điểm đang tới]. Điểm trước đó
    là điểm giao gần nhất đã COMPLETED (theo seq), hoặc kho hàng nếu chưa giao điểm nào."""
    loc = trip.get("last_location")
    stops = route.get("stops") or []
    next_stop = next((s for s in stops if s["status"] == "PENDING"), None)
    if not loc or not next_stop:
        return None
    prev = None
    for s in stops:
        if s["status"] == "COMPLETED":
            prev = s
    a = (prev["lat"], prev["lng"]) if prev else (route["depot_lat"], route["depot_lng"])
    b = (next_stop["lat"], next_stop["lng"])
    try:
        return distance_to_segment_m((loc["lat"], loc["lng"]), a, b)
    except Exception:
        logger.exception("Không tính được off_route_m cho tuyến %s", route.get("route_id"))
        return None


def evaluate_and_maybe_suggest(db: ExtDB, route: Dict[str, Any],
                               forced_trigger: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Gọi sau mỗi lần nhận GPS của một tuyến IN_PROGRESS (forced_trigger=None: chỉ late/at_risk/
    off_route tự động), hoặc thủ công từ services/exceptions.py khi có sự kiện cần đánh giá lại
    ngay (forced_trigger="vehicle_breakdown"/"new_order"...). Trả về đề xuất vừa tạo, hoặc None."""
    pending = [s for s in route["stops"] if s["status"] == "PENDING"]
    if len(pending) < 2 or not route.get("trip_id"):
        return None
    trip = legacy.get_trip(route["trip_id"])
    if not trip or not trip.get("last_location"):
        return None

    now_dt = legacy.parse_timestamp(now_iso())
    geo_stops = []
    for s in pending:
        deadline_s = None
        if s["deadline"]:
            deadline_s = max(0.0, (legacy.parse_timestamp(s["deadline"]) - now_dt).total_seconds())
        geo_stops.append(GeoStop(s["order_code"], s["lat"], s["lng"], 0.0, deadline_s))

    try:
        client = OsrmClient(OsrmConfig.from_sources(base_url=osrm_base_url(), max_attempts=2,
                                                    timeout_s=osrm_timeout_s(5.0)))
        time_matrix, distance_matrix = matrices_from_osrm(
            client, (trip["last_location"]["lat"], trip["last_location"]["lng"]), geo_stops)
    except OsrmError as exc:
        logger.warning("Bỏ qua đánh giá rủi ro trễ cho tuyến %s: không lấy được ma trận OSRM (%s)",
                       route["route_id"], exc)
        return None

    stops = [Stop(g.order_id, i + 1, g.service_s, g.deadline_s) for i, g in enumerate(geo_stops)]
    current_order = [s["order_code"] for s in pending]
    current_plan = evaluate_order(stops, time_matrix, distance_matrix, False, 0.0, 0.0, 0)
    if current_plan is None:
        return None  # thứ tự hiện tại có đoạn không đi được: để delay_alerts (hệ thống cũ) xử lý, không đoán thêm ở đây
    eta_by_id = {sr.order_id: sr.complete_s for sr in current_plan.stops}
    progress = [OrderProgress(g.order_id, g.deadline_s, eta_by_id.get(g.order_id)) for g in geo_stops]
    assessments = assess(progress, ALERT_CFG)

    last_reopt_epoch = None
    if route.get("last_reopt_at"):
        last_reopt_epoch = legacy.parse_timestamp(route["last_reopt_at"]).timestamp()
    off_route_m = _compute_off_route_m(route, trip)
    # GPS đã được hệ thống ETA cũ xác thực ở bước ingest_gps trước khi tới đây (fix không hợp lệ
    # thì record_gps trả "ignored": True và không gọi hàm này) — nên vị trí dùng để tính
    # off_route_m luôn tin cậy, position_ok=True là đúng, không phải giá trị mặc định bỏ ngỏ.
    decision = decide_reoptimization(assessments, len(pending), REOPT_CFG, now_dt.timestamp(),
                                     last_reopt_epoch, off_route_m=off_route_m, position_ok=True,
                                     plan_feasible=True)
    triggers = list(decision.triggers)
    allowed = decision.allowed
    if forced_trigger and not allowed and not decision.blockers:
        # Sự kiện thủ công (xe hỏng, thêm đơn mới...) luôn đáng đánh giá lại dù chưa trễ/chưa lệch
        # tuyến/chưa đủ lâu kể từ lần tính trước — miễn vẫn khả thi (đã qua kiểm tra blockers ở
        # decide_reoptimization: số điểm còn lại trong giới hạn, đủ điểm để đảo thứ tự).
        allowed = True
        triggers = [forced_trigger]
    if not allowed:
        return None

    db.execute("UPDATE routes SET last_reopt_at = ? WHERE route_id = ?", (now_iso(), route["route_id"]))
    res = replan(time_matrix, stops, current_order, COST_CFG, distance_matrix, now_s=0.0,
                max_stops=config.MAX_OPTIMIZE_STOPS, start_node=0, locked_first=current_order[0])
    if not res.adopted:
        return None

    # Tránh chồng đề xuất: nếu tuyến đang có đề xuất PENDING (nhân viên chưa kịp duyệt trong
    # min_interval_s và tuyến vẫn trễ), cập nhật ngay đề xuất đó thay vì chèn thêm bản ghi mới —
    # mỗi tuyến chỉ có tối đa 1 đề xuất đang chờ tại một thời điểm.
    existing = db.one("SELECT suggestion_id FROM reopt_suggestions WHERE route_id = ? AND status = 'PENDING'",
                      (route["route_id"],))
    if existing:
        suggestion_id = existing["suggestion_id"]
        db.execute(
            "UPDATE reopt_suggestions SET trigger = ?, current_sequence = ?, proposed_sequence = ?, "
            "improvement_s = ?, reason = ?, created_at = ? WHERE suggestion_id = ?",
            (",".join(triggers), json.dumps(current_order, ensure_ascii=False),
             json.dumps(res.chosen.sequence, ensure_ascii=False), res.improvement, res.reason, now_iso(),
             suggestion_id))
    else:
        suggestion_id = db.execute(
            "INSERT INTO reopt_suggestions(route_id, trigger, current_sequence, proposed_sequence, improvement_s, "
            "reason, created_at) VALUES (?,?,?,?,?,?,?)",
            (route["route_id"], ",".join(triggers), json.dumps(current_order, ensure_ascii=False),
             json.dumps(res.chosen.sequence, ensure_ascii=False), res.improvement, res.reason, now_iso())
        ).lastrowid
    notify_staff(db, "REOPT_SUGGESTED", "Có đề xuất tính lại thứ tự giao",
                f"Tuyến #{route['route_id']}: {res.reason}")
    return get_suggestion(db, suggestion_id)


def _parse(row: Dict[str, Any]) -> Dict[str, Any]:
    row["current_sequence"] = json.loads(row["current_sequence"])
    row["proposed_sequence"] = json.loads(row["proposed_sequence"])
    return row


def get_suggestion(db: ExtDB, suggestion_id: int) -> Dict[str, Any]:
    row = db.one("SELECT * FROM reopt_suggestions WHERE suggestion_id = ?", (suggestion_id,))
    return _parse(row) if row else None


def list_suggestions(db: ExtDB, route_id: int) -> List[Dict[str, Any]]:
    rows = db.all("SELECT * FROM reopt_suggestions WHERE route_id = ? ORDER BY suggestion_id DESC", (route_id,))
    return [_parse(r) for r in rows]


def decide_suggestion(db: ExtDB, user_id: int, route_id: int, suggestion_id: int, approve: bool) -> Dict[str, Any]:
    with db.tx():
        s = db.one("SELECT * FROM reopt_suggestions WHERE suggestion_id = ? AND route_id = ?",
                   (suggestion_id, route_id))
        if not s:
            raise ExtError(404, "Không tìm thấy đề xuất")
        if s["status"] != "PENDING":
            raise ExtError(409, "Đề xuất đã được xử lý trước đó")
        if approve:
            # apply_stop_sequence (services/routes.py, dùng chung với add_order_to_route và
            # simulation.apply_simulation) đổi CẢ route_stops LẪN trip["stops"] của hệ thống cũ —
            # trước PR này chỉ đổi route_stops, khiến process_gps_ping() của hệ thống cũ không
            # biết thứ tự mới (xem adapters/legacy_eta.reorder_trip_stops).
            apply_stop_sequence(db, route_id, json.loads(s["proposed_sequence"]))
        db.execute("UPDATE reopt_suggestions SET status = ?, decided_at = ?, decided_by = ? WHERE suggestion_id = ?",
                   ("APPROVED" if approve else "REJECTED", now_iso(), user_id, suggestion_id))
        audit.record(db, user_id, "REOPT_APPROVED" if approve else "REOPT_REJECTED",
                    "reopt_suggestion", suggestion_id, f"Tuyến #{route_id}")
    return _parse(db.one("SELECT * FROM reopt_suggestions WHERE suggestion_id = ?", (suggestion_id,)))
