from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from logistics.features.tracking import eta_gateway as legacy
from logistics.core import config
from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError
from logistics.features.places import geo_quality
from logistics.core.geo import haversine_km
from logistics.features.audit_log import audit_service as audit
from logistics.features.orders.lifecycle import set_order_status
from logistics.features.notifications.notifications import notify, notify_staff, order_customer_user
from logistics.features.orders.weights import too_heavy_note
from logistics.features.dispatch import dispatch_planner as planner
from logistics.features.dispatch import rescue_service as rescue
from logistics.features.dispatch import vrp_service as vrp
from logistics.features.delivery_routes.routes_service import (
    after_commit_sync, cancel_route_in_tx, create_route, driven_today_s, finish_route_if_done, get_route, owned_route, release_stops,
    upcoming_stops, waiting_for_pickup,
)

logger = logging.getLogger("logistics")
_LOCK = threading.RLock()
_FRESH = timedelta(minutes=15)
_RETURN_AFTER = timedelta(minutes=5)


def _where(db: ExtDB, member: Dict[str, Any], now: datetime) -> Tuple[Dict[str, float], bool]:
    since = (now - _FRESH).isoformat(timespec="seconds")
    sid = member["shipper_id"]
    seen = [db.one("SELECT last_lat AS lat, last_lng AS lng, last_seen_at AS at FROM shippers WHERE shipper_id = ? AND last_seen_at >= ?", (sid, since)),
            db.one("SELECT lat, lng, created_at AS at, recorded_at FROM gps_locations WHERE shipper_id = ? AND created_at >= ? ORDER BY gps_id DESC LIMIT 1",
                   (sid, since))]
    if known := [p for p in seen if p]:
        newest = max(known, key=lambda p: min(legacy.parse_timestamp(p[k]) for k in ("at", "recorded_at") if p.get(k)))
        return {"lat": newest["lat"], "lng": newest["lng"]}, True
    depot = db.one("SELECT lat, lng FROM depots ORDER BY depot_id = ? DESC, depot_id LIMIT 1", (member["depot_id"] or 0,))
    return (dict(depot) if depot else dict(config.DEFAULT_START)), False


def _shippers_to_skip(db: ExtDB, order_id: int, now: datetime, by_hand: bool) -> set:
    refused = {r["shipper_id"] for r in db.all(
        "SELECT s.shipper_id FROM audit_log a JOIN shippers s ON s.user_id = a.actor_user_id "
        "WHERE a.action IN ('ORDER_DECLINED','ORDER_NO_ANSWER') AND a.entity_type = 'order' AND a.entity_id = ?", (order_id,))}
    released = db.one("SELECT MAX(created_at) AS at FROM delivery_progress WHERE order_id = ? AND status = 'CONFIRMED'", (order_id,))["at"]
    if by_hand or not released or legacy.parse_timestamp(released) <= now - _RETURN_AFTER:
        return refused
    return refused | _previous_shippers(db, order_id)


def _previous_shippers(db: ExtDB, order_id: int) -> set:
    return {r["shipper_id"] for r in db.all("SELECT r.shipper_id FROM route_stops rs JOIN routes r ON r.route_id = rs.route_id "
                                            "WHERE rs.order_id = ?", (order_id,))}


def _candidates(db: ExtDB, order: Dict[str, Any], spot, now, by_hand) -> List[Tuple[Dict[str, Any], Dict[str, float], list, bool]]:
    dropped = _shippers_to_skip(db, order["order_id"], now, by_hand)
    out = []
    for c in vrp.load_crew(db):
        if c["accepting"] and c["shipper_id"] not in dropped and c["driven_s"] < c["shift_hours"] * 3600:
            at, real = _where(db, c, now)
            out.append(({**c, "mode": "idle"}, at, [], real))
    running = []
    for row in db.all("SELECT r.route_id, v.plate_number, v.vehicle_type, v.capacity_kg, s.shift_hours FROM routes r JOIN vehicles v "
                      "ON v.assigned_shipper_id = r.shipper_id JOIN shippers s ON s.shipper_id = r.shipper_id "
                      "WHERE r.status = 'IN_PROGRESS' AND v.status = 'ACTIVE' AND s.accepting = 1"):
        route = get_route(db, row["route_id"], with_live=False)
        if (route["shipper_id"] in dropped or any(not p["confirmed_at"] for p in route["pickups"])
                or any(s["order_id"] == order["order_id"] for s in route["stops"])):
            continue
        ahead = upcoming_stops(route)
        if ahead and driven_today_s(db, route["shipper_id"]) < row["shift_hours"] * 3600:
            at = rescue.position(db, route)
            running.append((haversine_km(at["lat"], at["lng"], spot["lat"], spot["lng"]), route["route_id"], row, route, at, ahead))
    for _, _, row, route, at, ahead in sorted(running, key=lambda x: x[:2])[:rescue.MAX_RUNNING]:
        out.append(({**row, "mode": "running", "shipper_id": route["shipper_id"], "full_name": route["shipper_name"],
                     "total_stops": len(route["stops"]), "carried": rescue.open_order_ids(route)}, at, ahead, True))
    return out


def _why_nobody(db: ExtDB, blocked: List[Dict[str, Any]]) -> str:
    if blocked:
        return "; ".join(f"{o['shipper_name']}: {o['blocked']}" for o in blocked[:3])
    if not db.one("SELECT 1 FROM vehicles v JOIN shippers s ON s.shipper_id = v.assigned_shipper_id JOIN users u ON u.user_id = s.user_id "
                  "WHERE v.status = 'ACTIVE' AND u.is_active = 1"):
        return "chưa có shipper nào được gán xe đang hoạt động (vào Quản lý phương tiện để gán xe)"
    return "mọi shipper đang bận, tạm nghỉ hoặc đã hết giờ làm"


def _rank(db: ExtDB, order: Dict[str, Any], by_hand: bool = False) -> Tuple[list, list, Dict[str, Any]]:
    now = datetime.now(timezone.utc)
    spot = {"lat": order["pickup_lat"], "lng": order["pickup_lng"], "label": "Điểm lấy hàng"}
    cache: Dict[Any, Any] = {}
    options = []
    previous = _previous_shippers(db, order["order_id"])
    for who, at, ahead, real in _candidates(db, order, spot, now, by_hand):
        o = rescue.evaluate(db, who, at, ahead, spot, [order], now, cache)
        o.update(start=at, known_place=real, stops_today=who.get("stops_today", who.get("total_stops", 0)))
        if not o["blocked"]:
            o["pickup_min"] = round((legacy.parse_timestamp(o["pickup_eta"]) - now).total_seconds() / 60, 1)
            o["rank"] = o["pickup_min"] * 60 + planner.LATE_WEIGHT * o["added_late_min"] * 60
        options.append(o)
    ready = sorted((o for o in options if not o["blocked"]), key=lambda o: (o["shipper_id"] in previous, o["rank"], o["stops_today"], o["shipper_id"]))
    return ready, [o for o in options if o["blocked"]], spot


def dispatch(db: ExtDB, order_id: int, announce: bool = True, by_hand: bool = False) -> bool:
    with _LOCK:
        order = db.one("SELECT * FROM orders WHERE order_id = ?", (order_id,))
        if order["status"] not in ("NEW", "CONFIRMED"):
            raise ExtError(409, "Đơn đã có shipper hoặc đã kết thúc")
        if not waiting_for_pickup(db, order):
            raise ExtError(409, "Đơn này không còn chờ lấy hàng tại chỗ khách: hãy chia tuyến từ kho")
        if order["status"] == "NEW":
            with db.tx():
                set_order_status(db, order_id, "CONFIRMED", None, "Hệ thống tự xác nhận")
        ready, blocked, spot = _rank(db, order, by_hand)
        for i, best in enumerate(ready):
            try:
                _assign(db, order, best, ready[i + 1:] + blocked, spot)
                return True
            except ExtError as exc:
                logger.info("Đơn %s: %s không nhận được (%s)", order["order_code"], best["shipper_name"], exc.detail)
        if announce:
            why = _why_nobody(db, blocked)
            with db.tx():
                notify_staff(db, "ORDER_WAITING", "Đơn chưa có shipper",
                             f"Đơn {order['order_code']} chưa gán được: {why}. Hệ thống tự thử lại khi có người rảnh.", order_id)
                notify(db, order_customer_user(db, order_id), "ORDER_WAITING", "Đang tìm shipper",
                       f"Đơn {order['order_code']}: {too_heavy_note(db, order_id) or 'đang chờ shipper rảnh. Bạn không cần đặt lại.'}", order_id)
        return False


def _assign(db: ExtDB, order: Dict[str, Any], best: Dict[str, Any], others: List[Dict[str, Any]], spot) -> None:
    oid, code = order["order_id"], order["order_code"]
    pickup = {"lat": spot["lat"], "lng": spot["lng"], "address": order["pickup_address"]}
    if best["mode"] == "running":
        with db.tx():
            target = get_route(db, best["route_id"], with_live=False)
            planned = [s["order_code"] for s in best["stops"]]
            if target["status"] != "IN_PROGRESS" or sorted(s["order_code"] for s in upcoming_stops(target)) != sorted(set(planned) - {code}):
                raise ExtError(409, "Tuyến vừa thay đổi")
            if db.one("SELECT status FROM orders WHERE order_id = ?", (oid,))["status"] != "CONFIRMED":
                raise ExtError(409, "Đơn vừa thay đổi")
            rescue.move_into_running(db, None, target, [oid], pickup, planned, "Hệ thống tự gán vào",
                                     ("Có đơn mới trên đường", f"Lấy hàng tại {order['pickup_address']} rồi giao đơn {code}."))
        route_id = target["route_id"]
    else:
        route_id = create_route(db, None, shipper_id=best["shipper_id"], order_ids=[oid], depot=best["start"], optimize=False,
                                planned=True, pickup=pickup)["route_id"]
    reasons = [f"{best['shipper_name']} tới lấy hàng sớm nhất, khoảng {best['pickup_min']:g} phút"
               + ("" if best["known_place"] else " (shipper chưa bật vị trí, tạm tính từ kho)")]
    if best["added_late_min"]:
        reasons.append(f"Làm khách khác trễ thêm {best['added_late_min']:g} phút")
    nxt = next((o for o in others if not o["blocked"]), None)
    if nxt:
        reasons.append(f"Người kế tiếp là {nxt['shipper_name']}, khoảng {nxt['pickup_min']:g} phút")
    confidence, note = vrp.confidence_of(best["source"], best["ratio"])
    keep = ("mode", "shipper_id", "shipper_name", "plate_number", "route_id", "blocked", "pickup_min", "added_travel_min", "added_late_min",
            "known_place")
    slim = lambda o: {k: o.get(k) for k in keep}  # noqa: E731
    proposal = {"method": "Tự gán shipper tới lấy sớm nhất", "chosen": slim(best), "others": [slim(o) for o in others[:4]], "reasons": reasons,
                "confidence": confidence, "confidence_note": note,
                "summary": {"routes_used": 1, "travel_min": best["added_travel_min"], "late_orders": best["late_orders"], "unassigned": 0}}
    with db.tx():
        decision_id = vrp.save_decision(db, None, {"orders": [oid]}, proposal, "AUTO")
        db.execute("UPDATE dispatch_decisions SET status = 'APPROVED', decided_at = ?, route_ids = ? WHERE decision_id = ?",
                   (now_iso(), json.dumps([route_id]), decision_id))
        notify_staff(db, "NEW_ORDER", "Đơn mới đã có shipper", f"Đơn {code}: {'. '.join(reasons)}.", oid)
        notify(db, order_customer_user(db, oid), "ORDER_CONFIRMED", "Đã tìm được shipper",
               f"{best['shipper_name']} sẽ tới lấy đơn {code} sau khoảng {best['pickup_min']:.0f} phút.", oid)


def dispatch_quietly(db: ExtDB, order_id: int, announce: bool = True) -> bool:
    try:
        return dispatch(db, order_id, announce)
    except Exception:
        logger.exception("Tự gán shipper cho đơn %s thất bại", order_id)
        return False


def retry_waiting(db: ExtDB) -> None:
    if not config.AUTO_DISPATCH:
        return
    for o in db.all("SELECT * FROM orders WHERE status = 'CONFIRMED' AND pickup_lat IS NOT NULL ORDER BY order_id"):
        if waiting_for_pickup(db, o):
            dispatch_quietly(db, o["order_id"], announce=False)


def report_place(db: ExtDB, user_id: int, lat: float, lng: float) -> Dict[str, Any]:
    place = geo_quality.check_delivery_point(lat, lng)
    if not place.ok and place.reason != "in_water":
        raise ExtError(422, f"Không nhận vị trí này: {place.message}")
    if db.execute("UPDATE shippers SET last_lat = ?, last_lng = ?, last_seen_at = ? WHERE user_id = ?",
                  (lat, lng, now_iso(), user_id)).rowcount != 1:
        raise ExtError(404, "Không tìm thấy hồ sơ shipper")
    retry_waiting(db)
    busy = db.one("SELECT 1 FROM shippers WHERE user_id = ? AND status = 'BUSY'", (user_id,))
    return {"ok": True, "has_work": bool(busy)}


def set_accepting(db: ExtDB, user_id: int, accepting: bool) -> Dict[str, Any]:
    if db.execute("UPDATE shippers SET accepting = ? WHERE user_id = ?", (int(accepting), user_id)).rowcount != 1:
        raise ExtError(404, "Không tìm thấy hồ sơ shipper")
    if accepting:
        retry_waiting(db)
    return {"accepting": accepting}


def decline(db: ExtDB, user: Dict[str, Any], route_id: int, order_id: int, reason: str = "") -> Dict[str, Any]:
    why = reason.strip() or "không nêu lý do"
    with db.tx():
        route = owned_route(db, user, route_id)
        stop = next((s for s in route["stops"] if s["order_id"] == order_id and s["status"] == "PENDING"), None)
        if route["status"] not in ("PLANNED", "IN_PROGRESS") or not stop:
            raise ExtError(409, "Đơn không còn trong tuyến của bạn")
        pickup = next((p for p in route["pickups"] if p["pickup_id"] == stop["pickup_id"]), None)
        if not pickup or pickup["from_route_id"]:
            raise ExtError(409, "Đơn do quản lý phân công: hãy liên hệ quản lý để đổi người")
        if pickup["confirmed_at"]:
            raise ExtError(409, "Bạn đã lấy hàng của đơn này: hãy giao tiếp hoặc báo sự cố")
        _take_back(db, route, stop, user["user_id"], f"shipper từ chối ({why})")
        audit.record(db, user["user_id"], "ORDER_DECLINED", "order", order_id, why)
        notify_staff(db, "ORDER_DECLINED", "Shipper từ chối đơn",
                     f"{route['shipper_name']} từ chối đơn {stop['order_code']}: {why}. Hệ thống đang tìm người khác.", order_id)
    _announce_if_waiting(db, order_id)
    return get_route(db, route_id)


def _take_back(db: ExtDB, route: Dict[str, Any], stop: Dict[str, Any], actor: Optional[int], reason: str) -> None:
    if len(route["stops"]) == 1 or all(s is stop or s["status"] == "CANCELLED" for s in route["stops"]):
        cancel_route_in_tx(db, route["route_id"], actor, reason)
        return
    release_stops(db, route["route_id"], [stop], actor, reason)
    after_commit_sync(db, route["route_id"])
    finish_route_if_done(db, route["route_id"], route["shipper_id"])
    db.after_commit(lambda: retry_waiting(db))


def give_back_unpicked(db: ExtDB, route_id: int, actor: Optional[int], reason: str) -> None:
    for oid in [s["order_id"] for s in get_route(db, route_id, with_live=False)["stops"] if s["status"] == "PENDING"]:
        route = get_route(db, route_id, with_live=False)
        stop = next(s for s in route["stops"] if s["order_id"] == oid)
        waiting = {p["pickup_id"] for p in route["pickups"] if not p["confirmed_at"] and not p["from_route_id"]}
        if stop["pickup_id"] in waiting:
            _take_back(db, route, stop, actor, reason)


def _announce_if_waiting(db: ExtDB, order_id: int) -> None:
    if config.AUTO_DISPATCH and db.one("SELECT status FROM orders WHERE order_id = ?", (order_id,))["status"] == "CONFIRMED":
        dispatch_quietly(db, order_id)


def check_unanswered(db: ExtDB) -> None:
    if not config.AUTO_DISPATCH or config.ANSWER_MIN <= 0:
        return
    before = (datetime.now(timezone.utc) - timedelta(minutes=config.ANSWER_MIN)).isoformat(timespec="seconds")
    for row in db.all("SELECT r.route_id, o.* FROM routes r JOIN route_stops rs ON rs.route_id = r.route_id AND rs.status = 'PENDING' "
                      "JOIN pickups p ON p.pickup_id = rs.pickup_id AND p.from_route_id IS NULL JOIN orders o ON o.order_id = rs.order_id "
                      "WHERE r.status = 'PLANNED' AND r.created_by IS NULL AND r.created_at < ?", (before,)):
        try:
            _replace_silent(db, row)
        except ExtError as exc:
            logger.info("Đơn %s: không đổi người (%s)", row["order_code"], exc.detail)
        except Exception:
            logger.exception("Không đổi được người cho đơn %s", row["order_code"])


def _replace_silent(db: ExtDB, order: Dict[str, Any]) -> None:
    oid, code = order["order_id"], order["order_code"]
    with _LOCK:
        someone = bool(_rank(db, order)[0])
        with db.tx():
            route = get_route(db, order["route_id"], with_live=False)
            if route["status"] != "PLANNED":
                raise ExtError(409, "Tuyến không còn chờ bắt đầu")
            stop = next(s for s in route["stops"] if s["order_id"] == oid)
            if someone:
                audit.record(db, route["shipper_user_id"], "ORDER_NO_ANSWER", "order", oid, f"chưa trả lời sau {config.ANSWER_MIN:g} phút")
                _take_back(db, route, stop, None, f"shipper chưa trả lời sau {config.ANSWER_MIN:g} phút")
            elif not db.one("SELECT 1 FROM notifications WHERE type = 'NO_ANSWER' AND order_id = ? AND created_at >= ?", (oid, route["created_at"])):
                notify(db, route["shipper_user_id"], "NO_ANSWER", "Đơn đang chờ bạn", f"Hãy bấm bắt đầu hoặc từ chối đơn {code}.", oid)
                notify_staff(db, "NO_ANSWER", "Shipper chưa trả lời",
                             f"{route['shipper_name']} chưa bắt đầu đơn {code} và chưa có ai thay được. Hãy gọi shipper.", oid)
    if someone:
        _announce_if_waiting(db, oid)
