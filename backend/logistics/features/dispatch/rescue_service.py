from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from logistics.features.tracking import eta_gateway as legacy
from logistics.core import config
from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError
from logistics.features.audit_log import audit_service as audit
from logistics.features.fleet.zones_service import find_violations
from logistics.core.geo import haversine_km
from logistics.features.orders.lifecycle import set_order_status
from logistics.features.notifications.notifications import notify
from logistics.features.orders.weights import total_kg
from logistics.features.orders.windows import seconds_until
from logistics.features.dispatch import dispatch_planner as planner
from logistics.features.dispatch import vrp_service as vrp
from logistics.features.delivery_routes.routes_service import (
    _check_capacity, _check_vehicle, add_pickup, after_commit_sync, apply_stop_sequence, cancel_route_in_tx, check_not_previously_in_route,
    create_route, get_route, release_stops, start_delivery_if_running, upcoming_stops,
)

MAX_RUNNING = 5


def open_order_ids(route: Dict[str, Any]) -> List[int]:
    return sorted(s["order_id"] for s in route["stops"] if s["status"] == "PENDING")


def position(db: ExtDB, route: Dict[str, Any]) -> Dict[str, float]:
    gps = db.one("SELECT lat, lng FROM gps_locations WHERE route_id = ? ORDER BY gps_id DESC LIMIT 1", (route["route_id"],))
    done = [s for s in route["stops"] if s["status"] in ("COMPLETED", "FAILED")]
    if gps:
        return {"lat": gps["lat"], "lng": gps["lng"]}
    if done:
        last = max(done, key=lambda s: s["completed_at"] or "")
        return {"lat": last["lat"], "lng": last["lng"]}
    return {"lat": route["depot_lat"], "lng": route["depot_lng"]}


def _job(s: Dict[str, Any], kg: float, now: datetime) -> planner.Job:
    return planner.Job(kg, (legacy.parse_timestamp(s["deadline"]) - now).total_seconds() if s["deadline"] else None, s["service_s"],
                       seconds_until(s["ready_at"], now))


def _what_fits(db: ExtDB, who: Dict[str, Any], current, orders) -> List[Dict[str, Any]]:
    room = legacy.max_stops_per_trip() - who.get("total_stops", 0)
    left = float("inf") if who["capacity_kg"] is None else who["capacity_kg"] - _carried_kg(db, who, current)
    taken = []
    for s in sorted(orders, key=lambda s: (s["deadline"] is None, s["deadline"] or "")):
        kg = total_kg(db, [s["order_id"]])
        if len(taken) < room and kg <= left + 1e-9:
            taken.append(s)
            left -= kg
    return taken


def _carried_kg(db: ExtDB, who: Dict[str, Any], current) -> float:
    return total_kg(db, who.get("carried", [s["order_id"] for s in current]))


def evaluate(db: ExtDB, who: Dict[str, Any], start, current, spot, orders, now, cache) -> Dict[str, Any]:
    kg = {s["order_id"]: total_kg(db, [s["order_id"]]) for s in [*orders, *current]}
    out = {"mode": who["mode"], "shipper_id": who["shipper_id"], "shipper_name": who["full_name"], "plate_number": who["plate_number"],
           "route_id": who.get("route_id"), "blocked": None}
    load = sum(kg[s["order_id"]] for s in orders) + _carried_kg(db, who, current)
    if who["capacity_kg"] is not None and load > who["capacity_kg"] + 1e-9:
        return {**out, "blocked": f"Không đủ tải: cần {load:g} kg, xe chở {who['capacity_kg']:g} kg"}
    if who.get("total_stops", 0) + len(orders) > legacy.max_stops_per_trip():
        return {**out, "blocked": f"Vượt {legacy.max_stops_per_trip()} điểm mỗi tuyến"}
    zones = find_violations(db, who["vehicle_type"], [(spot.get("label", "Chỗ xe hỏng"), spot["lat"], spot["lng"])] +
                            [(s["order_code"], s["lat"], s["lng"]) for s in orders])
    if zones:
        return {**out, "blocked": f"{zones[0]['point']} nằm trong khu vực cấm '{zones[0]['zone']}'"}
    points = [{"order_code": "LAY-HANG", **spot}, *orders, *current]
    cache_key = (start["lat"], start["lng"], who["vehicle_type"] if legacy.motorbike_url() else "", tuple(s["order_id"] for s in orders))
    if current or cache_key not in cache:
        cache[cache_key] = vrp.timed_matrices(start, points, now, who["vehicle_type"])
    t, _, source, ratio = cache[cache_key]
    jobs = [planner.Job(service_s=config.PICKUP_S), *(_job(s, kg[s["order_id"]], now) for s in [*orders, *current])]
    n = len(orders)
    old = list(range(n + 2, n + 2 + len(current)))
    route = planner.insert_after_pickup(t, jobs, old, 1, range(2, n + 2))
    new, before = planner.route_metrics(t, jobs, route), planner.route_metrics(t, jobs, old)
    arrive = dict(zip(route, new["arrive_s"]))
    return {**out, "source": source, "ratio": ratio,
            "added_travel_min": round((new["travel_s"] - before["travel_s"]) / 60, 1),
            "late_orders": new["late_count"], "own_late_before": before["late_count"],
            "added_late_min": round((new["late_s"] - before["late_s"]) / 60, 1),
            "cost": new["travel_s"] - before["travel_s"] + planner.LATE_WEIGHT * (new["late_s"] - before["late_s"]),
            "pickup_eta": (now + timedelta(seconds=arrive[1])).isoformat(timespec="seconds"),
            "stops": [{"order_id": points[x - 1]["order_id"], "order_code": points[x - 1]["order_code"], "rescued": x <= n + 1,
                       "eta": (now + timedelta(seconds=arrive[x])).isoformat(timespec="seconds")} for x in route if x != 1]}


def propose(db: ExtDB, user_id: Optional[int], route_id: int) -> Dict[str, Any]:
    broken = get_route(db, route_id, with_live=False)
    if broken["status"] != "IN_PROGRESS":
        raise ExtError(409, "Tuyến chưa xuất phát hoặc đã kết thúc: hãy hủy tuyến rồi chia lại đơn")
    orders = [s for s in broken["stops"] if s["status"] == "PENDING"]
    if not orders:
        raise ExtError(409, "Tuyến không còn đơn nào phải giao")
    if any(not p["confirmed_at"] for p in broken["pickups"]):
        raise ExtError(409, "Xe này còn hàng chưa lấy từ một xe hỏng khác; hãy hủy tuyến và chia lại bằng tay")
    now, spot = datetime.now(timezone.utc), position(db, broken)
    depot = {"lat": broken["depot_lat"], "lng": broken["depot_lng"]}
    cache: Dict[Any, Any] = {}
    crew = [({**c, "mode": "idle"}, depot, []) for c in vrp.load_crew(db) if c["shipper_id"] != broken["shipper_id"]]
    running = []
    for row in db.all("SELECT r.route_id, v.plate_number, v.vehicle_type, v.capacity_kg, s.accepting FROM routes r JOIN vehicles v "
                      "ON v.assigned_shipper_id = r.shipper_id JOIN shippers s ON s.shipper_id = r.shipper_id "
                      "WHERE r.status = 'IN_PROGRESS' AND v.status = 'ACTIVE' AND r.route_id != ?", (route_id,)):
        route = get_route(db, row["route_id"], with_live=False)
        if any(not p["confirmed_at"] for p in route["pickups"]) or not upcoming_stops(route):
            continue
        at = position(db, route)
        running.append((haversine_km(at["lat"], at["lng"], spot["lat"], spot["lng"]), row["route_id"], row, route, at))
    for _, _, row, route, at in sorted(running, key=lambda x: x[:2])[:MAX_RUNNING]:
        who = {**row, "mode": "running", "shipper_id": route["shipper_id"], "full_name": route["shipper_name"],
               "total_stops": len(route["stops"]), "carried": open_order_ids(route)}
        crew.append((who, at, upcoming_stops(route)))
    options = [evaluate(db, who, at, current, spot, orders, now, cache) for who, at, current in crew]
    resting = {who["shipper_id"] for who, _, _ in crew if not who["accepting"]}
    feasible = sorted((o for o in options if not o["blocked"]), key=lambda o: (o["shipper_id"] in resting, o["cost"]))
    blocked = [o for o in options if o["blocked"]]
    if not feasible:
        parts = [(who, at, current, some) for who, at, current in crew if (some := _what_fits(db, who, current, orders))]
        partial = [(len(some), evaluate(db, who, at, current, spot, some, now, cache)) for who, at, current, some in parts]
        feasible = [o for _, o in sorted(((n, o) for n, o in partial if not o["blocked"]), key=lambda x: (-x[0], x[1]["cost"]))]
    if not feasible:
        why = "; ".join(f"{o['shipper_name']}: {o['blocked']}" for o in blocked[:3])
        raise ExtError(409, "Không có ai nhận được các đơn này" + (f" ({why})" if why else ": không có shipper rảnh hay xe đang chạy nào"))
    best = feasible[0]
    taken = {s["order_id"] for s in best["stops"] if s["rescued"]}
    left_behind = [s["order_code"] for s in orders if s["order_id"] not in taken]
    where = "từ kho" if best["mode"] == "idle" else f"đang chạy tuyến #{best['route_id']}"
    reasons = [f"{best['shipper_name']} ({where}) tốn thêm {best['added_travel_min']:g} phút chạy, "
               f"thêm {best['added_late_min']:g} phút trễ hạn"]
    if best["shipper_id"] in resting:
        reasons.insert(0, f"{best['shipper_name']} đang tạm nghỉ: hãy gọi trước khi duyệt")
    if len(feasible) > 1:
        nxt = feasible[1]
        reasons.append(f"Người kế tiếp là {nxt['shipper_name']}: {nxt['added_travel_min']:g} phút chạy, {nxt['added_late_min']:g} phút trễ")
    if left_behind:
        reasons.append(f"Không ai chở hết. Còn {len(left_behind)} đơn trên xe hỏng, duyệt xong hãy tìm tiếp người thứ hai: "
                       + ", ".join(left_behind))
    if best["mode"] == "running" and best["late_orders"] > best["own_late_before"]:
        reasons.append(f"Sau khi nhận, tuyến này dự kiến có {best['late_orders']} đơn trễ hạn")
    confidence, note = vrp.confidence_of(best["source"], best["ratio"])
    slim = lambda o: {k: v for k, v in o.items() if k not in ("cost", "source", "ratio", "own_late_before")}  # noqa: E731
    proposal = {"method": "Cứu đơn xe hỏng", "summary": {"orders": len(taken)}, "left_behind": left_behind, "route_id": route_id, "pickup": spot,
                "chosen": slim(best), "others": [slim(o) for o in (feasible[1:] + blocked)[:4]], "reasons": reasons,
                "confidence": confidence,
                "confidence_note": f"{note}. Giả định chuyển hàng mất {config.PICKUP_S / 60:.0f} phút"}
    target = get_route(db, best["route_id"], with_live=False) if best["mode"] == "running" else None
    snapshot = {"orders": open_order_ids(broken), "target_orders": open_order_ids(target) if target else None, "depot": depot}
    with db.tx():
        db.execute("UPDATE dispatch_decisions SET status = 'REJECTED', decided_at = ? WHERE kind = 'RESCUE' "
                   "AND source_route_id = ? AND status = 'PROPOSED'", (now_iso(), route_id))
        decision_id = vrp.save_decision(db, user_id, snapshot, proposal, "RESCUE", route_id)
    return {"decision_id": decision_id, "status": "PROPOSED", **proposal}


def approve(db: ExtDB, user_id: int, decision_id: int) -> Dict[str, Any]:
    row = vrp.get_decision(db, decision_id)
    p, seen = json.loads(row["proposal"]), json.loads(row["input_snapshot"])
    chosen, source_id = p["chosen"], row["source_route_id"]
    pickup = {**p["pickup"], "from_route_id": source_id}
    rescued = [s["order_id"] for s in chosen["stops"] if s["rescued"]]
    stale = ExtError(409, "Tình hình đã thay đổi so với lúc đề xuất; hãy tính lại")
    with db.tx():
        vrp.claim(db, decision_id, "APPROVED", user_id)
        source = get_route(db, source_id, with_live=False)
        if source["status"] != "IN_PROGRESS" or open_order_ids(source) != seen["orders"]:
            raise stale
        target = None
        if chosen["mode"] == "running":
            target = get_route(db, chosen["route_id"], with_live=False)
            if target["status"] != "IN_PROGRESS" or open_order_ids(target) != seen["target_orders"]:
                raise stale
            _check_vehicle(db, target["shipper_id"])
            for oid in rescued:
                check_not_previously_in_route(target, oid)
        elif not any(c["shipper_id"] == chosen["shipper_id"] for c in vrp.load_crew(db)):
            raise stale
        if set(rescued) == set(seen["orders"]):
            cancel_route_in_tx(db, source_id, user_id, "Xe hỏng, chuyển đơn cho xe khác")
        else:
            release_stops(db, source_id, [s for s in source["stops"] if s["order_id"] in rescued], user_id, "Xe hỏng, chuyển cho xe khác")
            after_commit_sync(db, source_id)
        if target:
            move_into_running(
                db, user_id, target, rescued, pickup, [s["order_code"] for s in chosen["stops"]], f"Chuyển từ xe hỏng (tuyến #{source_id}) sang",
                ("Ghé lấy hàng từ xe hỏng", f"Tuyến #{target['route_id']} có thêm {len(rescued)} đơn. Ghé lấy hàng tại "
                                            f"{pickup['lat']:.5f}, {pickup['lng']:.5f} trước khi giao các đơn đó."))
            db.execute("UPDATE dispatch_decisions SET route_ids = ? WHERE decision_id = ?", (json.dumps([target["route_id"]]), decision_id))
        audit.record(db, user_id, "RESCUE_APPROVED", "route", source_id, f"{len(rescued)} đơn sang {chosen['shipper_name']}")
    if target:
        return {"decision_id": decision_id, "created_routes": [get_route(db, target["route_id"])], "failed_groups": [], "unassigned": [],
                "unassigned_order_codes": []}
    codes = [s["order_code"] for s in chosen["stops"]]
    try:
        created = create_route(db, user_id, shipper_id=chosen["shipper_id"], order_ids=rescued, depot=seen["depot"], optimize=False,
                               planned=True, pickup=pickup)
    except ExtError as exc:
        return {"decision_id": decision_id, "created_routes": [], "unassigned": [], "unassigned_order_codes": codes,
                "failed_groups": [{"shipper_id": chosen["shipper_id"], "order_codes": codes,
                                   "reason": f"{exc.detail}. Các đơn đã về chờ phân công"}]}
    db.execute("UPDATE dispatch_decisions SET route_ids = ? WHERE decision_id = ?", (json.dumps([created["route_id"]]), decision_id))
    return {"decision_id": decision_id, "created_routes": [created], "failed_groups": [], "unassigned": [], "unassigned_order_codes": []}


def move_into_running(db: ExtDB, user_id: Optional[int], target, order_ids: List[int], pickup, sequence: List[str], how: str,
                      notice: Tuple[str, str]) -> None:
    route_id = target["route_id"]
    _check_capacity(db, target["shipper_id"], open_order_ids(target) + order_ids)
    pickup_id = add_pickup(db, route_id, pickup)
    seq = max(s["seq"] for s in target["stops"])
    for i, oid in enumerate(order_ids, start=1):
        order = db.one("SELECT * FROM orders WHERE order_id = ?", (oid,))
        db.execute("INSERT INTO route_stops(route_id, order_id, seq, pickup_id) VALUES (?,?,?,?)", (route_id, oid, seq + i, pickup_id))
        set_order_status(db, oid, "ASSIGNED", user_id, f"{how} tuyến #{route_id}")
        start_delivery_if_running(db, target, order, user_id)
    apply_stop_sequence(db, route_id, sequence)
    after_commit_sync(db, route_id)
    notify(db, target["shipper_user_id"], "ASSIGNMENT", *notice)
