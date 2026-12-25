from __future__ import annotations

import dataclasses
import json
import math
import statistics
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from logistics.features.tracking import eta_gateway as legacy
from logistics.core import config
from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError
from logistics.features.audit_log import audit_service as audit
from logistics.features.fleet import settings_service as settings
from logistics.features.fleet.zones_service import find_violations
from logistics.core.geo import haversine_km
from logistics.features.orders.weights import total_kg
from logistics.features.orders.windows import seconds_until
from logistics.features.dispatch import dispatch_planner as planner
from logistics.features.dispatch.heuristic import travel_matrices
from logistics.features.delivery_routes.routes_service import (
    create_route, driven_today_s, refuse_waiting_for_pickup, vn_midnight,
)

_READY = "s.status = 'AVAILABLE' AND v.status = 'ACTIVE' AND u.is_active = 1"
WEIGHT_WORKLOAD, WEIGHT_FIT = 60, 40


def _bearing_deg(depot: Dict[str, float], lat: float, lng: float) -> float:
    dy = lat - depot["lat"]
    dx = (lng - depot["lng"]) * math.cos(math.radians(depot["lat"]))
    return math.degrees(math.atan2(dy, dx)) % 360


def _load_orders(db: ExtDB, order_ids: List[int]) -> List[Dict[str, Any]]:
    if not order_ids:
        raise ExtError(422, "Cần ít nhất một đơn")
    if len(set(order_ids)) != len(order_ids):
        raise ExtError(422, "Danh sách đơn bị trùng")
    orders = []
    for oid in order_ids:
        o = db.one("SELECT * FROM orders WHERE order_id = ?", (oid,))
        if not o:
            raise ExtError(404, f"Không tìm thấy đơn {oid}")
        if o["status"] != "CONFIRMED":
            raise ExtError(409, f"Đơn {o['order_code']} chưa ở trạng thái 'Đã xác nhận'")
        refuse_waiting_for_pickup(db, o)
        orders.append({**o, "weight_kg": total_kg(db, [oid])})
    return orders


def load_crew(db: ExtDB, shipper_ids: Optional[List[int]] = None) -> List[Dict[str, Any]]:
    if shipper_ids is not None and len(set(shipper_ids)) != len(shipper_ids):
        raise ExtError(422, "Danh sách shipper bị trùng")
    midnight = vn_midnight()
    crew = db.all(
        "SELECT s.shipper_id, u.full_name, v.plate_number, v.vehicle_type, v.capacity_kg, v.depot_id, s.shift_hours, s.accepting, "
        "(SELECT COUNT(*) FROM route_stops rs JOIN routes r ON r.route_id = rs.route_id WHERE r.shipper_id = s.shipper_id "
        " AND rs.status != 'CANCELLED' AND r.created_at >= ?) AS stops_today "
        "FROM shippers s JOIN users u ON u.user_id = s.user_id JOIN vehicles v ON v.assigned_shipper_id = s.shipper_id "
        f"WHERE {_READY} ORDER BY s.shipper_id", (midnight.isoformat(timespec="seconds"),))
    for c in crew:
        c["driven_s"] = driven_today_s(db, c["shipper_id"])
    if shipper_ids is not None:
        crew = [c for c in crew if c["shipper_id"] in set(shipper_ids)]
    return crew


def timed_matrices(depot: Dict[str, float], points: List[Dict[str, Any]], now: datetime, vehicle_type: Optional[str] = None):
    with legacy.vehicle_routing(vehicle_type):
        t, dist, source = travel_matrices(depot, points)
    ratio = None
    if source == "OSRM":
        legs = [(a, b) for row_t, row_d in zip(t, dist) for a, b in zip(row_t, row_d) if a and b]
        if legs:
            ratio = legacy.congestion_ratio(statistics.median(a for a, _ in legs), statistics.median(b for _, b in legs), now)
        if ratio:
            t = [[None if x is None else x * ratio for x in row] for row in t]
    return t, dist, source, ratio


def confidence_of(source: str, ratio: Optional[float]):
    if source != "OSRM":
        return "low", "OSRM không phản hồi: thời gian ước lượng theo đường chim bay"
    if not ratio:
        return "medium", "Thời gian chạy theo OSRM, chưa có hệ số kẹt xe"
    return "medium", f"Thời gian chạy theo OSRM nhân hệ số kẹt xe {ratio:.2f}; chưa kiểm bằng chuyến đo thật"


def _sweep(orders, depot, t, jobs, trucks, max_stops: int) -> List[List[int]]:
    k = len(trucks)
    order = sorted(range(1, len(orders) + 1), key=lambda i: _bearing_deg(depot, orders[i - 1]["lat"], orders[i - 1]["lng"]))
    size = min(max_stops, max(1, math.ceil(len(order) / k)))
    routes: List[List[int]] = [[] for _ in trucks]
    for v, start in enumerate(range(0, min(len(order), size * k), size)):
        group = order[start:start + size]
        if planner.fits(jobs, trucks[v], group):
            alone, own = [planner.Truck()], trucks[v].times or t
            routes[v] = planner.solve([[own[a][b] for b in [0, *group]] for a in [0, *group]], [jobs[x - 1] for x in group],
                                      alone, max_stops=len(group), time_limit_s=0.2)[0][0]
            routes[v] = [group[i - 1] for i in routes[v]]
    return routes


def _score(member, load_kg: float, max_stops_today: int) -> int:
    workload = 1 - member["stops_today"] / max_stops_today if max_stops_today else 1.0
    fit = min(1.0, load_kg / member["capacity_kg"]) if member["capacity_kg"] else 0.5
    return round(WEIGHT_WORKLOAD * workload + WEIGHT_FIT * fit)


def _match_crew(routes, jobs, trucks, crew) -> List[List[int]]:
    busiest = max(c["stops_today"] for c in crew)
    value = lambda v, r: _score(crew[v], sum(jobs[x - 1].weight_kg for x in r), busiest) if r else 0  # noqa: E731
    routes = list(routes)
    improved = True
    while improved:
        improved = False
        for a in range(len(routes)):
            for b in range(a + 1, len(routes)):
                ra, rb = routes[a], routes[b]
                if (crew[a]["vehicle_type"] == crew[b]["vehicle_type"] and planner.fits(jobs, trucks[a], rb) and planner.fits(jobs, trucks[b], ra)
                        and planner.in_shift(None, jobs, trucks[a], rb) and planner.in_shift(None, jobs, trucks[b], ra)
                        and value(a, rb) + value(b, ra) > value(a, ra) + value(b, rb)):
                    routes[a], routes[b], improved = rb, ra, True
    return routes


def _route_cost(rates, vehicle_type: str, dist, metrics, route) -> Optional[float]:
    rate = rates.get(vehicle_type)
    if not rate:
        return None
    km = sum((dist[a][b] or 0.0) for a, b in zip([0, *route], route)) / 1000.0
    return round(km * rate["per_km"] + metrics["duration_s"] / 3600.0 * rate["per_hour"])


def _summary(jobs, trips, crew, trucks, dists, rates) -> Dict[str, Any]:
    used = [(v, r, planner.route_metrics(trucks[v].times, jobs, r, start)) for v, r, start in trips]
    m = [x for _, _, x in used]
    costs = [_route_cost(rates, crew[v]["vehicle_type"], dists[v], x, r) for v, r, x in used]
    return {
        "cost_vnd": None if None in costs or not costs else sum(costs),
        "routes_used": len(m), "travel_min": round(sum(x["travel_s"] for x in m) / 60, 1),
        "late_orders": sum(x["late_count"] for x in m), "late_min": round(sum(x["late_s"] for x in m) / 60, 1),
        "unassigned": len(jobs) - sum(len(r) for _, r, _ in trips),
        "longest_route_min": round(max((x["duration_s"] for x in m), default=0) / 60, 1),
    }


def _why_unassigned(jobs, node: int, trucks, limit: int) -> str:
    job = jobs[node - 1]
    allowed = [k for k in trucks if node not in k.forbidden]
    if not allowed:
        return "Điểm giao nằm trong khu vực cấm của mọi xe đang rảnh"
    if all(k.capacity_kg is not None and job.weight_kg > k.capacity_kg for k in allowed):
        return f"Đơn nặng {job.weight_kg:g} kg, vượt tải trọng của mọi xe được phép vào"
    if not any(planner.in_shift(None, jobs, k, [node]) for k in allowed):
        return "Không shipper nào còn đủ giờ làm hôm nay để giao đơn này rồi về kho"
    return (f"Các xe đã đủ tải, đủ {limit} điểm mỗi lượt hoặc hết giờ làm sau {config.MAX_TRIPS_PER_DAY} lượt; "
            "thêm shipper hoặc để hôm sau")


def _num(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".") if x >= 1000 else f"{x:g}"


def _compare_reason(chosen, other, name: str) -> List[str]:
    out = []
    for key, less, unit in (("unassigned", "Giao được thêm", "đơn"), ("late_orders", "Ít hơn", "đơn trễ hạn"),
                            ("late_min", "Bớt", "phút trễ hạn"), ("travel_min", "Bớt", "phút chạy xe"),
                            ("cost_vnd", "Rẻ hơn", "đồng")):
        if chosen[key] is None or other[key] is None:
            continue
        diff = round(other[key] - chosen[key], 1)
        if diff > 0:
            out.append(f"{less} {_num(diff)} {unit} so với {name}")
        elif diff < 0:
            out.append(f"Đổi lại: thêm {_num(-diff)} {unit} so với {name}")
    return out or [f"Kết quả ngang với {name}"]


def _later_trips(jobs, routes, trucks, max_stops: int):
    trips = [(v, r, 0.0) for v, r in enumerate(routes) if r]
    left = sorted(set(range(1, len(jobs) + 1)) - {x for r in routes for x in r})
    ends = [planner.route_metrics(k.times, jobs, r)["back_s"] + config.RELOAD_S if r else 0.0 for k, r in zip(trucks, routes)]
    for _ in range(config.MAX_TRIPS_PER_DAY - 1):
        if not left:
            break
        idx = [0, *left]
        again = [dataclasses.replace(k, start_s=end, times=[[k.times[a][b] for b in idx] for a in idx],
                                     forbidden=frozenset(i for i, x in enumerate(left, start=1) if x in k.forbidden))
                 for k, end in zip(trucks, ends)]
        own = [jobs[x - 1] for x in left]
        found, dropped = planner.solve(again[0].times, own, again, max_stops=max_stops, time_limit_s=config.DISPATCH_PLAN_S / 2)
        if len(dropped) == len(left):
            break
        for v, r in enumerate(found):
            if r:
                trips.append((v, [left[i - 1] for i in r], ends[v]))
                ends[v] = planner.route_metrics(again[v].times, own, r, ends[v])["back_s"] + config.RELOAD_S
        left = [left[i - 1] for i in dropped]
    return trips


def _plan_depot(db: ExtDB, depot: Dict[str, Any], orders: List[Dict[str, Any]], crew: List[Dict[str, Any]],
                now: datetime, rates) -> Dict[str, Any]:
    points = [(i, o["lat"], o["lng"]) for i, o in enumerate(orders, start=1)] + [(0, depot["lat"], depot["lng"])]
    types = {c["vehicle_type"] for c in crew}
    forbidden = {vt: frozenset(v["point"] for v in find_violations(db, vt, points)) for vt in types}
    crew = [c for c in crew if 0 not in forbidden[c["vehicle_type"]]]
    if not crew:
        raise ExtError(422, "Kho hàng nằm trong khu vực cấm của mọi xe đang rảnh")
    jobs = [planner.Job(o["weight_kg"], None if not o["deadline"] else
                        (legacy.parse_timestamp(o["deadline"]) - now).total_seconds(), o["service_s"],
                        seconds_until(o["ready_at"], now)) for o in orders]
    own = {vt for vt in types if vt == "MOTORBIKE" and legacy.motorbike_url()}
    by_type = {vt: timed_matrices(depot, orders, now, vt) for vt in own}
    shared = timed_matrices(depot, orders, now) if types - own else None
    matrix = [by_type.get(c["vehicle_type"]) or shared for c in crew]
    trucks = [planner.Truck(c["capacity_kg"], forbidden[c["vehicle_type"]], m[0],
                            max(0.0, c["shift_hours"] * 3600 - c["driven_s"])) for c, m in zip(crew, matrix)]
    t, dists = matrix[0][0], [m[1] for m in matrix]

    max_stops = legacy.max_stops_per_trip()
    routes, _ = planner.solve(t, jobs, trucks, max_stops=max_stops, time_limit_s=config.DISPATCH_PLAN_S)
    sweep = _sweep(orders, depot, t, jobs, trucks, max_stops)
    swept = planner.plan_cost(t, jobs, sweep, trucks) < planner.plan_cost(t, jobs, routes, trucks) - 1e-6
    if swept:
        routes, sweep = sweep, routes
    routes = _match_crew(routes, jobs, trucks, crew)
    trips = _later_trips(jobs, routes, trucks, max_stops)
    trip_no: Dict[int, int] = {}

    busiest = max(c["stops_today"] for c in crew)
    plan_routes = []
    for v, r, start in trips:
        trip_no[v] = trip_no.get(v, 0) + 1
        m = planner.route_metrics(trucks[v].times, jobs, r, start)
        load = sum(jobs[x - 1].weight_kg for x in r)
        me = crew[v]
        reasons = [f"Xe {me['plate_number']} chở {load:g}/{me['capacity_kg']:g} kg ({load / me['capacity_kg']:.0%} tải)"
                   if me["capacity_kg"] else f"Xe {me['plate_number']} chưa khai tải trọng: không kiểm được {load:g} kg",
                   f"Hôm nay đã nhận {me['stops_today']} điểm giao"]
        if not me["accepting"]:
            reasons.insert(0, "Đang tạm nghỉ: hãy gọi trước khi duyệt")
        if trip_no[v] > 1:
            reasons.insert(0, f"Lượt {trip_no[v]}: các xe không chở hết trong một lượt nên xe này về kho lấy hàng chạy tiếp")
        if m["wait_s"] >= 60:
            reasons.append(f"Chờ khách tới giờ nhận tổng cộng {m['wait_s'] / 60:.0f} phút")
        if me["vehicle_type"] != "MOTORBIKE" and m["travel_s"] > 4 * 3600:
            reasons.append("Lái hơn 4 giờ: ô tô kinh doanh vận tải không được lái liên tục quá 4 giờ, cần sắp chỗ nghỉ")
        if m["late_count"]:
            reasons.append(f"Vẫn có {m['late_count']} đơn dự kiến trễ hạn")
        others = []
        for w, c in enumerate(crew):
            if w == v:
                continue
            blocked = ("Có điểm nằm trong khu vực cấm của loại xe này" if trucks[w].forbidden.intersection(r) else
                       "Quá tải trọng xe" if not planner.fits(jobs, trucks[w], r) else
                       "Đang nhận tuyến khác trong phương án này" if routes[w] else
                       "Không đủ giờ làm hôm nay" if not planner.in_shift(None, jobs, trucks[w], r) else None)
            others.append({"shipper_id": c["shipper_id"], "shipper_name": c["full_name"], "plate_number": c["plate_number"],
                           "score": _score(c, load, busiest), "not_chosen_because": blocked or "Điểm phù hợp không cao hơn"})
        plan_routes.append({
            "shipper_id": me["shipper_id"], "shipper_name": me["full_name"], "plate_number": me["plate_number"],
            "vehicle_type": me["vehicle_type"], "score": _score(me, load, busiest), "load_kg": round(load, 2),
            "capacity_kg": me["capacity_kg"], "travel_min": round(m["travel_s"] / 60, 1),
            "duration_min": round(m["duration_s"] / 60, 1), "reasons": reasons,
            "cost_vnd": _route_cost(rates, me["vehicle_type"], dists[v], m, r),
            "depot": {"lat": depot["lat"], "lng": depot["lng"]}, "depot_name": depot.get("name"),
            "trip_no": trip_no[v], "start_at": (now + timedelta(seconds=start)).isoformat(timespec="seconds"),
            "back_at": (now + timedelta(seconds=m["back_s"])).isoformat(timespec="seconds"),
            "stops": [{"order_id": orders[x - 1]["order_id"], "order_code": orders[x - 1]["order_code"],
                       "eta": (now + timedelta(seconds=a)).isoformat(timespec="seconds"), "deadline": orders[x - 1]["deadline"],
                       "ready_at": orders[x - 1]["ready_at"], "wait_min": round(max(0.0, jobs[x - 1].ready_s - a) / 60, 1),
                       "late": jobs[x - 1].due_s is not None
                       and max(a, jobs[x - 1].ready_s) + jobs[x - 1].service_s > jobs[x - 1].due_s}
                      for x, a in zip(r, m["arrive_s"])],
            "alternatives": sorted(others, key=lambda c: -c["score"])[:3],
        })
    served = {x for _, r, _ in trips for x in r}
    limit = planner.stop_limit(len(jobs), len(crew), max_stops)
    return {
        "routes": plan_routes, "swept": swept, "limit": limit, "source": matrix[0][2], "ratio": matrix[0][3],
        "chosen": _summary(jobs, trips, crew, trucks, dists, rates),
        "rejected": _summary(jobs, [(v, r, 0.0) for v, r in enumerate(sweep) if r], crew, trucks, dists, rates),
        "unassigned": [{"order_id": o["order_id"], "order_code": o["order_code"],
                        "reason": _why_unassigned(jobs, i, trucks, limit)}
                       for i, o in enumerate(orders, start=1) if i not in served]}


def _split_by_depot(depots: List[Dict[str, Any]], orders, crew):
    groups = {d["depot_id"]: (d, [], []) for d in depots}
    for o in orders:
        near = min(depots, key=lambda d: haversine_km(d["lat"], d["lng"], o["lat"], o["lng"]))
        groups[near["depot_id"]][1].append(o)
    busy = [g for g in groups.values() if g[1]]
    for c in crew:
        if c["depot_id"] in groups:
            groups[c["depot_id"]][2].append(c)
    for c in crew:
        if c["depot_id"] not in groups:
            max(busy, key=lambda g: len(g[1]) / (len(g[2]) + 0.5))[2].append(c)
    return busy


def _merge(parts: List[Dict[str, Any]]) -> Dict[str, Any]:
    out = {k: round(sum(p[k] for p in parts), 1) for k in ("routes_used", "travel_min", "late_orders", "late_min", "unassigned")}
    costs = [p["cost_vnd"] for p in parts if p["routes_used"]]
    return {**out, "longest_route_min": max(p["longest_route_min"] for p in parts),
            "cost_vnd": None if None in costs or not costs else sum(costs)}


def propose(db: ExtDB, user_id: int, *, order_ids: List[int], depot: Optional[Dict[str, float]] = None,
            shipper_ids: Optional[List[int]] = None, depot_id: Optional[int] = None) -> Dict[str, Any]:
    orders = _load_orders(db, order_ids)
    crew = load_crew(db, shipper_ids)
    if not crew:
        raise ExtError(422, "Không có shipper nào đang rảnh (AVAILABLE) và có xe đang hoạt động để phân tuyến")
    resting = [c["full_name"] for c in crew if not c["accepting"]] if shipper_ids is None else []
    if shipper_ids is None:
        crew = [c for c in crew if c["accepting"]]
    if not crew:
        raise ExtError(422, f"Các shipper rảnh đều đang tạm nghỉ: {', '.join(resting)}. Hãy gọi họ, hoặc chọn đích danh để vẫn chia đơn")
    now = datetime.now(timezone.utc)
    if depot:
        groups = [(depot, orders, crew)]
    else:
        depots = settings.list_depots(db)
        if depot_id is not None:
            depots = [d for d in depots if d["depot_id"] == depot_id]
            crew = [c for c in crew if c["depot_id"] in (None, depot_id)]
        if not depots:
            raise ExtError(422, "Chưa khai báo kho nào: thêm kho hoặc nhập toạ độ kho")
        if not crew:
            raise ExtError(422, "Không có shipper rảnh nào thuộc kho này")
        groups = _split_by_depot(depots, orders, crew)

    rates = settings.cost_rates(db)
    plans, stranded = [], []
    for place, own_orders, own_crew in groups:
        if own_crew:
            plans.append(_plan_depot(db, place, own_orders, own_crew, now, rates))
        else:
            stranded += [{"order_id": o["order_id"], "order_code": o["order_code"],
                          "reason": f"Kho {place['name']} không có shipper rảnh"} for o in own_orders]
    if not plans:
        raise ExtError(422, "Các kho có đơn đều không có shipper rảnh")
    chosen, rejected = _merge([p["chosen"] for p in plans]), _merge([p["rejected"] for p in plans])
    chosen["unassigned"] += len(stranded)
    rejected["unassigned"] += len(stranded)
    ours, theirs = "Tối ưu theo tải và hạn giao", "Chia theo góc quanh kho"
    if all(p["swept"] for p in plans):
        ours, theirs = theirs, ours
    worst = next((p for p in plans if p["source"] != "OSRM"), plans[0])
    confidence, note = confidence_of(worst["source"], worst["ratio"])
    warnings = [f"{o['order_code']}: {o['address_note']}" for o in orders if o["address_status"] == "mismatch"]
    if unweighed := [o["order_code"] for o in orders if o["weight_kg"] <= 0]:
        warnings.append(f"Chưa khai cân nặng, tính 0 kg: {', '.join(unweighed)}")
    if resting:
        warnings.append(f"Đang tạm nghỉ, không chia đơn: {', '.join(resting)}")
    if chosen["cost_vnd"] is None:
        warnings.append("Chưa nhập đơn giá theo loại xe nên không tính được chi phí")
    proposal = {
        "method": ours, "summary": chosen, "routes": [r for p in plans for r in p["routes"]],
        "unassigned": [u for p in plans for u in p["unassigned"]] + stranded,
        "reasons": _compare_reason(chosen, rejected, theirs[0].lower() + theirs[1:]),
        "rejected_option": {"method": theirs, "summary": rejected},
        "criteria": {"late_weight": planner.LATE_WEIGHT, "max_stops_per_shipper": max(p["limit"] for p in plans),
                     "shipper_score": f"{WEIGHT_WORKLOAD}% ít việc trong ngày, {WEIGHT_FIT}% xe vừa với hàng"},
        "confidence": confidence, "confidence_note": note, "warnings": warnings,
    }
    snapshot = {"orders": [{k: o[k] for k in ("order_id", "order_code", "lat", "lng", "ready_at", "deadline", "weight_kg", "service_s")}
                           for o in orders], "crew": crew}
    return {"decision_id": save_decision(db, user_id, snapshot, proposal), "status": "PROPOSED", **proposal}


def save_decision(db: ExtDB, user_id: Optional[int], snapshot, proposal, kind: str = "ASSIGN",
                  source_route_id: Optional[int] = None) -> int:
    return db.execute(
        "INSERT INTO dispatch_decisions(input_snapshot, proposal, created_by, created_at, kind, source_route_id) "
        "VALUES (?,?,?,?,?,?)", (json.dumps(snapshot, ensure_ascii=False), json.dumps(proposal, ensure_ascii=False), user_id,
                                 now_iso(), kind, source_route_id)).lastrowid


def get_decision(db: ExtDB, decision_id: int) -> Dict[str, Any]:
    row = db.one("SELECT * FROM dispatch_decisions WHERE decision_id = ?", (decision_id,))
    if not row:
        raise ExtError(404, "Không tìm thấy đề xuất")
    return row


def claim(db: ExtDB, decision_id: int, status: str, user_id: int) -> Dict[str, Any]:
    row = get_decision(db, decision_id)
    if db.execute("UPDATE dispatch_decisions SET status = ?, decided_by = ?, decided_at = ? WHERE decision_id = ? "
                  "AND status = 'PROPOSED'", (status, user_id, now_iso(), decision_id)).rowcount != 1:
        raise ExtError(409, "Đề xuất này đã được xử lý")
    return row


def approve(db: ExtDB, user_id: int, decision_id: int) -> Dict[str, Any]:
    row = claim(db, decision_id, "APPROVED", user_id)
    proposal = json.loads(row["proposal"])
    created, failed, stuck = [], [], set()
    try:
        for r in proposal["routes"]:
            trip_no = r.get("trip_no", 1)
            try:
                if r["shipper_id"] in stuck:
                    raise ExtError(409, "Lượt trước của shipper này không tạo được")
                created.append(create_route(db, user_id, shipper_id=r["shipper_id"], depot=r["depot"], optimize=False,
                                            planned=True, trip_no=trip_no, order_ids=[s["order_id"] for s in r["stops"]]))
            except ExtError as exc:
                stuck.add(r["shipper_id"])
                failed.append({"shipper_id": r["shipper_id"], "order_codes": [s["order_code"] for s in r["stops"]],
                               "reason": exc.detail})
    finally:
        if created:
            db.execute("UPDATE dispatch_decisions SET route_ids = ? WHERE decision_id = ?",
                       (json.dumps([c["route_id"] for c in created]), decision_id))
            audit.record(db, user_id, "DISPATCH_APPROVED", "dispatch_decision", decision_id, f"Tạo {len(created)} tuyến")
        else:
            db.execute("UPDATE dispatch_decisions SET status = 'PROPOSED', decided_by = NULL, decided_at = NULL "
                       "WHERE decision_id = ?", (decision_id,))
    return {"decision_id": decision_id, "created_routes": created, "failed_groups": failed,
            "unassigned_order_codes": [u["order_code"] for u in proposal["unassigned"]], "unassigned": proposal["unassigned"]}


def reject(db: ExtDB, user_id: int, decision_id: int) -> Dict[str, Any]:
    with db.tx():
        claim(db, decision_id, "REJECTED", user_id)
        audit.record(db, user_id, "DISPATCH_REJECTED", "dispatch_decision", decision_id)
    return {"decision_id": decision_id, "status": "REJECTED"}


def _outcome(db: ExtDB, route_ids: List[int]) -> Optional[Dict[str, Any]]:
    if not route_ids:
        return None
    marks = ",".join("?" * len(route_ids))
    stops = db.all("SELECT rs.status, rs.completed_at, o.deadline FROM route_stops rs JOIN orders o ON o.order_id = rs.order_id "
                   f"WHERE rs.route_id IN ({marks})", tuple(route_ids))
    done = [s for s in stops if s["status"] == "COMPLETED"]
    return {"stops": len(stops), "delivered": len(done), "failed": sum(s["status"] == "FAILED" for s in stops),
            "open": sum(s["status"] == "PENDING" for s in stops),
            "late_orders": sum(bool(s["deadline"]) and legacy.parse_timestamp(s["completed_at"]) >
                               legacy.parse_timestamp(s["deadline"]) for s in done)}


def list_decisions(db: ExtDB, limit: int = 20) -> List[Dict[str, Any]]:
    out = []
    for r in db.all("SELECT d.*, u.full_name AS decided_by_name FROM dispatch_decisions d LEFT JOIN users u "
                    "ON u.user_id = d.decided_by WHERE d.kind IN ('ASSIGN', 'AUTO') ORDER BY d.decision_id DESC LIMIT ?", (max(1, min(limit, 100)),)):
        p, ids = json.loads(r["proposal"]), json.loads(r["route_ids"] or "[]")
        out.append({"decision_id": r["decision_id"], "kind": r["kind"], "status": r["status"], "created_at": r["created_at"],
                    "decided_at": r["decided_at"], "decided_by_name": r["decided_by_name"], "method": p["method"],
                    "reasons": p["reasons"], "expected": p["summary"], "route_ids": ids, "actual": _outcome(db, ids),
                    "proposal": p if r["status"] == "PROPOSED" and r["kind"] == "ASSIGN" else None})
    return out


def plan_multi_vehicle_routes(db: ExtDB, staff_user_id: int, *, order_ids: List[int], depot: Optional[Dict[str, float]] = None,
                              shipper_ids: Optional[List[int]] = None, depot_id: Optional[int] = None) -> Dict[str, Any]:
    proposal = propose(db, staff_user_id, order_ids=order_ids, depot=depot, shipper_ids=shipper_ids, depot_id=depot_id)
    return approve(db, staff_user_id, proposal["decision_id"])
