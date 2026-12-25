from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from logistics.features.tracking import eta_gateway as legacy
from logistics.features.tracking.eta_gateway import (
    CostConfig, GeoStop, NoFeasibleOrderError, OsrmClient, OsrmError, Stop, evaluate_order, matrices_from_osrm,
    optimize,
)
from logistics.core.config import DEFAULT_SERVICE_S, MAX_OPTIMIZE_STOPS
from logistics.core.db import ExtDB
from logistics.core.errors import ExtError
from logistics.features.delivery_routes.routes_service import (
    after_commit_sync, refuse_waiting_for_pickup, _check_capacity, _check_vehicle, check_not_previously_in_route,
    _check_restricted_zones, apply_stop_sequence, cancel_route_in_tx, get_route, remaining_service_s,
    start_delivery_if_running, upcoming_stops, vehicle_type,
)
from logistics.features.orders.lifecycle import set_order_status
from logistics.features.notifications.notifications import notify, order_customer_user
from logistics.features.audit_log import audit_service as audit

SCENARIOS = ("vehicle_delay", "remove_order", "add_order")

_COST_CFG = CostConfig(late_weight=3.0, time_weight=1.0, risk_margin=0.0, min_improvement=0.0)


def _osrm_client() -> OsrmClient:
    return legacy.osrm_client()


def _origin(route: Dict[str, Any]) -> tuple:
    if route.get("trip_id"):
        trip = legacy.get_trip(route["trip_id"])
        if trip and trip.get("last_location"):
            return (trip["last_location"]["lat"], trip["last_location"]["lng"])
    return (route["depot_lat"], route["depot_lng"])


def _geo_stop(s: Dict[str, Any]) -> GeoStop:
    now = datetime.now(timezone.utc)
    deadline_s = None
    if s.get("deadline"):
        deadline_s = max(0.0, (legacy.parse_timestamp(s["deadline"]) - now).total_seconds())
    return GeoStop(s["order_code"], s["lat"], s["lng"], remaining_service_s(s, now), deadline_s)


def _plan_to_dict(plan) -> Optional[Dict[str, Any]]:
    if plan is None:
        return None
    return {
        "sequence": plan.sequence,
        "total_time_s": plan.total_time_s,
        "total_distance_m": plan.total_distance_m,
        "late_count": plan.late_count,
        "total_lateness_s": plan.total_lateness_s,
        "stops": [
            {"order_code": r.order_id, "eta_min": round(r.arrival_s / 60, 1),
            "deadline_s": r.deadline_s, "late": r.late, "lateness_s": r.lateness_s}
            for r in plan.stops
        ],
    }


def _best_order(stops, time_matrix, distance_matrix):
    if len(stops) <= MAX_OPTIMIZE_STOPS:
        try:
            return optimize(time_matrix, stops, distance_matrix, return_to_depot=False, cost=_COST_CFG).optimal
        except NoFeasibleOrderError:
            return None
    *current, added = stops
    plans = [evaluate_order([*current[:i], added, *current[i:]], time_matrix, distance_matrix, False, 0.0, 0.0, 0)
             for i in range(len(stops))]
    return min((p for p in plans if p), key=lambda p: p.total_time_s + _COST_CFG.late_weight * p.total_lateness_s, default=None)


def simulate(db: ExtDB, user: Dict[str, Any], route_id: int, *, scenario: str,
            vehicle_delay_min: Optional[float] = None, remove_order_id: Optional[int] = None,
            add_order: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if scenario not in SCENARIOS:
        raise ExtError(422, f"Kịch bản không hợp lệ: {scenario}")
    route = get_route(db, route_id, with_live=False)
    if user["role"] == "shipper" and route["shipper_user_id"] != user["user_id"]:
        raise ExtError(403, "Tuyến này không thuộc về bạn")
    if route["status"] not in ("PLANNED", "IN_PROGRESS"):
        raise ExtError(409, "Tuyến đã kết thúc hoặc đã huỷ, không còn gì để mô phỏng")

    pending = upcoming_stops(route)
    if not pending:
        raise ExtError(409, "Tuyến không còn điểm nào để mô phỏng")
    origin = _origin(route)
    baseline_geo = [_geo_stop(s) for s in pending]

    if scenario == "remove_order":
        if remove_order_id is None:
            raise ExtError(422, "Cần remove_order_id")
        target = next((s for s in pending if s["order_id"] == remove_order_id), None)
        if not target:
            raise ExtError(404, "Đơn này không ở trạng thái chờ giao trên tuyến")
        scenario_geo = [g for g in baseline_geo if g.order_id != target["order_code"]]
        if not scenario_geo:
            raise ExtError(409, "Đây là điểm cuối cùng còn lại, không còn gì để mô phỏng sau khi bỏ")
    elif scenario == "add_order":
        if not add_order or "lat" not in add_order or "lng" not in add_order:
            raise ExtError(422, "Cần add_order gồm lat, lng (và deadline tuỳ chọn)")
        if len(baseline_geo) + 1 > legacy.max_stops_per_trip():
            raise ExtError(422, f"Thêm điểm sẽ vượt giới hạn {legacy.max_stops_per_trip()} điểm/tuyến")
        new_stop = _geo_stop({"order_code": "__NEW__", "lat": add_order["lat"], "lng": add_order["lng"],
                              "deadline": add_order.get("deadline"),
                              "service_s": add_order.get("service_s", DEFAULT_SERVICE_S)})
        scenario_geo = baseline_geo + [new_stop]
    else:
        if vehicle_delay_min is None or vehicle_delay_min < 0:
            raise ExtError(422, "Cần vehicle_delay_min >= 0")
        scenario_geo = baseline_geo

    try:
        with legacy.vehicle_routing(vehicle_type(db, route["shipper_id"])):
            client = _osrm_client()
            base_tm, base_dm = matrices_from_osrm(client, origin, baseline_geo)
            if scenario_geo is baseline_geo:
                scen_tm, scen_dm = base_tm, base_dm
            else:
                scen_tm, scen_dm = matrices_from_osrm(client, origin, scenario_geo)
    except OsrmError as exc:
        raise ExtError(503, f"Không lấy được dữ liệu OSRM để mô phỏng: {exc}")

    base_stops = [Stop(g.order_id, i + 1, g.service_s, g.deadline_s) for i, g in enumerate(baseline_geo)]
    baseline_plan = evaluate_order(base_stops, base_tm, base_dm, False, 0.0, 0.0, 0)

    if scenario == "vehicle_delay":
        scenario_stops = base_stops
        scenario_plan = evaluate_order(scenario_stops, scen_tm, scen_dm, False, vehicle_delay_min * 60, 0.0, 0)
    elif scenario == "remove_order":
        scenario_stops = [Stop(g.order_id, i + 1, g.service_s, g.deadline_s) for i, g in enumerate(scenario_geo)]
        scenario_plan = evaluate_order(scenario_stops, scen_tm, scen_dm, False, 0.0, 0.0, 0)
    else:
        scenario_stops = [Stop(g.order_id, i + 1, g.service_s, g.deadline_s) for i, g in enumerate(scenario_geo)]
        scenario_plan = _best_order(scenario_stops, scen_tm, scen_dm)

    baseline = _plan_to_dict(baseline_plan)
    result = _plan_to_dict(scenario_plan)
    delta = None
    if baseline and result:
        delta = {
            "time_s": result["total_time_s"] - baseline["total_time_s"],
            "distance_m": (result["total_distance_m"] - baseline["total_distance_m"])
            if result["total_distance_m"] is not None and baseline["total_distance_m"] is not None else None,
            "late_count": result["late_count"] - baseline["late_count"],
        }
    return {
        "route_id": route_id, "scenario": scenario,
        "baseline": baseline, "result": result, "delta": delta,
        "feasible": result is not None,
    }


def apply_simulation(db: ExtDB, user: Dict[str, Any], route_id: int, *, scenario: str,
                     remove_order_id: Optional[int] = None, add_order_id: Optional[int] = None) -> Dict[str, Any]:
    if scenario == "vehicle_delay":
        raise ExtError(422, "Kịch bản vehicle_delay không đổi thứ tự điểm, không có gì để áp dụng")
    if scenario not in ("remove_order", "add_order"):
        raise ExtError(422, f"Kịch bản không hợp lệ: {scenario}")

    if scenario == "remove_order":
        if remove_order_id is None:
            raise ExtError(422, "Cần remove_order_id")
        route = get_route(db, route_id, with_live=False)
        if user["role"] == "shipper" and route["shipper_user_id"] != user["user_id"]:
            raise ExtError(403, "Tuyến này không thuộc về bạn")
        if route["status"] != "PLANNED":
            raise ExtError(409, "Chỉ gỡ được đơn khỏi tuyến CHƯA bắt đầu giao; với tuyến đang chạy, "
                                "nhân viên hủy tuyến rồi gán lại các đơn chưa giao")
        pending = [s for s in route["stops"] if s["status"] == "PENDING"]
        target = next((s for s in pending if s["order_id"] == remove_order_id), None)
        if not target:
            raise ExtError(404, "Đơn này không ở trạng thái chờ giao trên tuyến")
        with db.tx():
            db.execute("UPDATE route_stops SET status = 'CANCELLED' WHERE route_id = ? AND order_id = ?",
                       (route_id, remove_order_id))
            set_order_status(db, remove_order_id, "CANCELLED", user["user_id"],
                             "Gỡ khỏi tuyến (áp dụng kết quả mô phỏng what-if)")
            after_commit_sync(db, route_id)
            if len(pending) <= 1:
                cancel_route_in_tx(db, route_id, user["user_id"], "Đã gỡ đơn cuối cùng")
            notify(db, order_customer_user(db, remove_order_id), "STATUS_UPDATE", "Đơn hàng đã bị hủy",
                   f"Đơn {target['order_code']} đã bị hủy.", remove_order_id)
            audit.record(db, user["user_id"], "SIMULATION_APPLIED", "route", route_id,
                        f"remove_order: gỡ đơn {target['order_code']}")
        return get_route(db, route_id)

    if add_order_id is None:
        raise ExtError(422, "Cần add_order_id (đơn đã 'Đã xác nhận', chưa gán tuyến nào)")
    order = db.one("SELECT * FROM orders WHERE order_id = ?", (add_order_id,))
    if not order:
        raise ExtError(404, "Không tìm thấy đơn")
    if order["status"] != "CONFIRMED":
        raise ExtError(409, f"Đơn {order['order_code']} không ở trạng thái 'Đã xác nhận' (có thể đã được gán tuyến khác)")
    route = get_route(db, route_id, with_live=False)
    refuse_waiting_for_pickup(db, order)
    check_not_previously_in_route(route, add_order_id)
    _check_capacity(db, route["shipper_id"], [s["order_id"] for s in route["stops"] if s["status"] == "PENDING"] + [add_order_id])
    _check_restricted_zones(db, route["shipper_id"], {"lat": route["depot_lat"], "lng": route["depot_lng"]}, [order])

    preview = simulate(db, user, route_id, scenario="add_order",
                       add_order={"lat": order["lat"], "lng": order["lng"], "deadline": order["deadline"],
                                  "service_s": order["service_s"]})
    if not preview["feasible"]:
        raise ExtError(409, "Không tìm được thứ tự khả thi khi thêm đơn này (vi phạm hạn chót của các điểm khác)")
    sequence = [order["order_code"] if code == "__NEW__" else code for code in preview["result"]["sequence"]]

    with db.tx():
        route = get_route(db, route_id, with_live=False)
        if route["status"] not in ("PLANNED", "IN_PROGRESS"):
            raise ExtError(409, "Tuyến đã kết thúc hoặc đã huỷ, không thể thêm đơn")
        check_not_previously_in_route(route, add_order_id)
        open_ids = [s["order_id"] for s in route["stops"] if s["status"] == "PENDING"]
        _check_vehicle(db, route["shipper_id"])
        _check_capacity(db, route["shipper_id"], open_ids + [add_order_id])
        next_seq = max((s["seq"] for s in route["stops"]), default=0) + 1
        db.execute("INSERT INTO route_stops(route_id, order_id, seq) VALUES (?,?,?)", (route_id, add_order_id, next_seq))
        set_order_status(db, add_order_id, "ASSIGNED", user["user_id"],
                         f"Thêm vào tuyến #{route_id} (áp dụng kết quả mô phỏng what-if)")
        start_delivery_if_running(db, route, order, user["user_id"])
        apply_stop_sequence(db, route_id, sequence)
        audit.record(db, user["user_id"], "SIMULATION_APPLIED", "route", route_id,
                    f"add_order: thêm đơn {order['order_code']}")
    return get_route(db, route_id)
