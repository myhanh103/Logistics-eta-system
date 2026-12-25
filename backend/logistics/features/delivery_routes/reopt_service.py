from __future__ import annotations

import dataclasses
import json
import logging
import time
from typing import Any, Dict, List, Optional

from logistics.features.tracking import eta_gateway as legacy
from logistics.features.tracking.eta_gateway import (
    AlertConfig, CostConfig, GeoStop, OrderProgress, OsrmError, OsrmUnavailableError, ReoptConfig, Stop, assess,
    decide_reoptimization, distance_to_segment_m, evaluate_order, matrices_from_osrm, replan,
)
from logistics.core import config
from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError
from logistics.features.audit_log import audit_service as audit
from logistics.features.notifications.notifications import notify_staff
from logistics.features.orders.windows import seconds_until
from logistics.features.dispatch import dispatch_planner as planner
from logistics.features.dispatch import heuristic
from logistics.features.delivery_routes.routes_service import (
    apply_stop_sequence, get_route, is_stop_done, remaining_service_s, upcoming_stops, vehicle_type,
)

logger = logging.getLogger("logistics")

ALERT_CFG = AlertConfig(at_risk_buffer_s=legacy.AT_RISK_BUFFER_MIN * 60.0)
REOPT_CFG = ReoptConfig(trigger_on_at_risk=True, off_route_m=config.REOPT_OFF_ROUTE_M,
                        min_interval_s=config.REOPT_MIN_INTERVAL_S,
                        lock_next=True, max_stops=config.MAX_OPTIMIZE_STOPS)
COST_CFG = CostConfig(late_weight=3.0, time_weight=1.0, risk_margin=0.0,
                      min_improvement=config.REOPT_MIN_IMPROVEMENT_S)


class _Pause:
    def __init__(self, seconds: float):
        self._seconds, self._until = seconds, 0.0

    def active(self) -> bool:
        return time.monotonic() < self._until

    def start(self) -> None:
        self._until = time.monotonic() + self._seconds

    def reset(self) -> None:
        self._until = 0.0


osrm_pause = _Pause(30.0)


def _too_soon(route: Dict[str, Any], now_dt) -> bool:
    last = route.get("last_reopt_at")
    return bool(last) and (now_dt - legacy.parse_timestamp(last)).total_seconds() < REOPT_CFG.min_interval_s


def _compute_off_route_m(route: Dict[str, Any], trip: Dict[str, Any]) -> Optional[float]:
    loc = trip.get("last_location")
    stops = route.get("stops") or []
    upcoming = upcoming_stops(route, trip)
    next_stop = upcoming[0] if upcoming else None
    if not loc or not next_stop:
        return None
    ahead = {s["order_id"] for s in upcoming}
    prev = None
    for s in stops:
        if is_stop_done(s) or (s.get("arrived_at") and s["order_id"] not in ahead):
            prev = s
    a = (prev["lat"], prev["lng"]) if prev else (route["depot_lat"], route["depot_lng"])
    b = (next_stop["lat"], next_stop["lng"])
    try:
        return distance_to_segment_m((loc["lat"], loc["lng"]), a, b)
    except Exception:
        logger.exception("Không tính được off_route_m cho tuyến %s", route.get("route_id"))
        return None


@dataclasses.dataclass
class _HeuristicResult:
    adopted: bool
    chosen: Any
    improvement: Optional[float]
    reason: str


def _heuristic_replan(time_matrix, distance_matrix, stops, current_order) -> _HeuristicResult:
    node_of = {s.order_id: s.node for s in stops}
    by_node = {s.node: s for s in stops}
    nodes = [node_of[c] for c in current_order]
    if any(s.deadline_s is not None for s in stops):
        method = "chèn rồi cải thiện, có xét hạn giao"
        order = heuristic.order_by_deadline(time_matrix, [planner.Job(0.0, s.deadline_s, s.service_s) for s in stops], nodes)
    else:
        method = "nearest-neighbor + 2-opt"
        order = heuristic.nn_two_opt(time_matrix, nodes, locked_first=nodes[0])
    cand = evaluate_order([by_node[n] for n in order], time_matrix, distance_matrix, False, 0.0, COST_CFG.risk_margin, 0)
    cur = evaluate_order([by_node[node_of[c]] for c in current_order], time_matrix, distance_matrix, False, 0.0,
                         COST_CFG.risk_margin, 0)
    if cand is None or cur is None:
        return _HeuristicResult(False, cur, None, "Theo heuristic: không đánh giá được thứ tự (đoạn đường không đi được).")

    def cost(p):
        return COST_CFG.late_weight * p.total_risk_lateness_s + COST_CFG.time_weight * p.total_time_s

    gain = cost(cur) - cost(cand)
    if gain > COST_CFG.min_improvement:
        return _HeuristicResult(True, cand, gain, f"Bằng heuristic ({method}, không bảo đảm tối ưu): "
                                f"chi phí giảm {gain:.2f} > ngưỡng {COST_CFG.min_improvement:g}, đề xuất thứ tự mới.")
    return _HeuristicResult(False, cur, gain, f"Theo heuristic: chi phí chỉ giảm {gain:.2f} <= ngưỡng "
                            f"{COST_CFG.min_improvement:g}, giữ kế hoạch hiện tại.")


def evaluate_and_maybe_suggest(db: ExtDB, route: Dict[str, Any],
                               forced_trigger: Optional[str] = None) -> Optional[Dict[str, Any]]:
    if not route.get("trip_id"):
        return None
    trip = legacy.get_trip(route["trip_id"])
    if not trip or not trip.get("last_location"):
        return None
    if any(not p["confirmed_at"] for p in route["pickups"]):
        return None
    pending = upcoming_stops(route, trip)
    if len(pending) < 2:
        return None

    now_dt = legacy.parse_timestamp(now_iso())
    if not forced_trigger and (osrm_pause.active() or _too_soon(route, now_dt)):
        return None
    geo_stops = []
    for s in pending:
        deadline_s = None
        if s["deadline"]:
            deadline_s = max(0.0, (legacy.parse_timestamp(s["deadline"]) - now_dt).total_seconds())
        geo_stops.append(GeoStop(s["order_code"], s["lat"], s["lng"], remaining_service_s(s, now_dt), deadline_s))

    try:
        with legacy.vehicle_routing(vehicle_type(db, route["shipper_id"])):
            time_matrix, distance_matrix = matrices_from_osrm(
                legacy.osrm_client(), (trip["last_location"]["lat"], trip["last_location"]["lng"]), geo_stops)
    except OsrmError as exc:
        if isinstance(exc, OsrmUnavailableError):
            osrm_pause.start()
        logger.warning("Bỏ qua đánh giá rủi ro trễ cho tuyến %s: không lấy được ma trận OSRM (%s)",
                       route["route_id"], exc)
        return None

    stops = [Stop(g.order_id, i + 1, g.service_s, g.deadline_s) for i, g in enumerate(geo_stops)]
    current_order = [s["order_code"] for s in pending]
    current_plan = evaluate_order(stops, time_matrix, distance_matrix, False, 0.0, 0.0, 0)
    if current_plan is None:
        return None
    eta_by_id = {sr.order_id: sr.complete_s for sr in current_plan.stops}
    progress = [OrderProgress(g.order_id, g.deadline_s, eta_by_id.get(g.order_id)) for g in geo_stops]
    assessments = assess(progress, ALERT_CFG)

    last_reopt_epoch = None
    if route.get("last_reopt_at"):
        last_reopt_epoch = legacy.parse_timestamp(route["last_reopt_at"]).timestamp()
    off_route_m = _compute_off_route_m(route, trip)
    use_heuristic = len(pending) > config.MAX_OPTIMIZE_STOPS
    cfg = dataclasses.replace(REOPT_CFG, max_stops=len(pending)) if use_heuristic else REOPT_CFG
    decision = decide_reoptimization(assessments, len(pending), cfg, now_dt.timestamp(),
                                     last_reopt_epoch, off_route_m=off_route_m, position_ok=True,
                                     plan_feasible=True)
    triggers = list(decision.triggers)
    allowed = decision.allowed
    if forced_trigger and not allowed and not decision.blockers:
        allowed = True
        triggers = [forced_trigger]
    if not allowed:
        return None

    if use_heuristic:
        res = _heuristic_replan(time_matrix, distance_matrix, stops, current_order)
    else:
        res = replan(time_matrix, stops, current_order, COST_CFG, distance_matrix, now_s=0.0,
                     max_stops=config.MAX_OPTIMIZE_STOPS, start_node=0, locked_first=current_order[0])

    if res.adopted and any(s["ready_at"] for s in pending):
        jobs = [planner.Job(0.0, g.deadline_s, g.service_s, seconds_until(s["ready_at"], now_dt)) for g, s in zip(geo_stops, pending)]
        node = {code: i for i, code in enumerate(current_order, start=1)}
        if (planner.plan_cost(time_matrix, jobs, [[node[c] for c in res.chosen.sequence]], [planner.Truck()])
                >= planner.plan_cost(time_matrix, jobs, [list(node.values())], [planner.Truck()])):
            return None

    with db.tx():
        fresh = get_route(db, route["route_id"], with_live=False)
        if fresh["status"] != "IN_PROGRESS" or [s["order_code"] for s in upcoming_stops(fresh)] != current_order:
            return None
        db.execute("UPDATE routes SET last_reopt_at = ? WHERE route_id = ?", (now_iso(), route["route_id"]))
        if not res.adopted:
            return None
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
            apply_stop_sequence(db, route_id, json.loads(s["proposed_sequence"]))
        db.execute("UPDATE reopt_suggestions SET status = ?, decided_at = ?, decided_by = ? WHERE suggestion_id = ?",
                   ("APPROVED" if approve else "REJECTED", now_iso(), user_id, suggestion_id))
        audit.record(db, user_id, "REOPT_APPROVED" if approve else "REOPT_REJECTED",
                    "reopt_suggestion", suggestion_id, f"Tuyến #{route_id}")
    return _parse(db.one("SELECT * FROM reopt_suggestions WHERE suggestion_id = ?", (suggestion_id,)))
