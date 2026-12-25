import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from logistics.features.tracking import eta_gateway as legacy
from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError
from logistics.core.geo import haversine_km
from logistics.features.tracking import risk_model
import logging

from logistics.features.tracking.trip_state_service import STOP_ARRIVAL_RADIUS_M, trip_state_service
from logistics.features.tracking.alerts_service import resolve_alerts, send_alert_notifications, update_alert
from logistics.features.delivery_routes import reopt_service as reopt
from logistics.features.orders.windows import trip_etas
from logistics.features.delivery_routes.routes_service import (
    finish_route_if_done, get_route, has_open_stops, leave_via_behind, next_order_eta, owned_route, upcoming_stops,
    vehicle_type,
)

logger = logging.getLogger("logistics")


_route_locks: Dict[int, threading.Lock] = defaultdict(threading.Lock)


def record_gps(db: ExtDB, user: Dict[str, Any], route_id: int, *, lat: float, lng: float,
               speed_kmh: Optional[float], timestamp: Optional[str],
               accuracy_m: Optional[float] = None) -> Dict[str, Any]:
    route = owned_route(db, user, route_id)
    ts = timestamp or datetime.now(timezone.utc).isoformat()
    if route["status"] != "IN_PROGRESS":
        return _keep_late_point(db, route, lat, lng, speed_kmh, ts, accuracy_m)
    with _route_locks[route_id]:
        _refuse_old_clock(route, ts)
        if not trip_state_service.would_ignore(route["trip_id"], lat, lng, ts):
            leave_via_behind(db, route, lat, lng)
        with legacy.vehicle_routing(vehicle_type(db, route["shipper_id"])):
            resp = legacy.ingest_gps(trip_id=route["trip_id"], device_id=route["vehicle_id"], lat=lat, lng=lng,
                                     speed_kmh=speed_kmh, timestamp=ts)
        if resp.ignored:
            return {"ignored": True, "reason": resp.reason, "route": get_route(db, route_id)}
        with db.tx():
            route = get_route(db, route_id, with_live=False)
            if route["status"] != "IN_PROGRESS":
                raise ExtError(409, "Tuyến chưa bắt đầu hoặc đã kết thúc")
            sync_after_gps(db, route, resp, lat, lng, speed_kmh, ts, accuracy_m)
        if has_open_stops(db, route_id):
            try:
                reopt.evaluate_and_maybe_suggest(db, get_route(db, route_id))
            except Exception:
                logger.exception("Đánh giá rủi ro trễ/đề xuất tính lại thất bại cho tuyến %s", route_id)
    past = _past_via(route)
    return {"ignored": False, "delay_risk": past["delay_risk"] if past else resp.delay_risk,
            "updated_eta_min": past["updated_eta_min"] if past else resp.updated_eta_min,
            "next_stop": past["next_stop"] if past else resp.next_stop_id, "completed_stops": resp.completed_stops,
            "arrived_stops": resp.arrived_stops, "message": resp.message,
            "route": get_route(db, route_id)}


def _refuse_old_clock(route: Dict[str, Any], ts: str) -> None:
    try:
        moment = legacy.parse_timestamp(ts)
    except ValueError:
        return
    if moment < legacy.parse_timestamp(route["started_at"]) - timedelta(days=1):
        raise ExtError(422, "Giờ của thiết bị sai quá nhiều so với lúc bắt đầu tuyến, hãy chỉnh lại đồng hồ")


def _keep_late_point(db: ExtDB, route: Dict[str, Any], lat: float, lng: float, speed, ts: str, accuracy_m) -> Dict[str, Any]:
    route_id, moment = route["route_id"], None
    try:
        moment = legacy.parse_timestamp(ts)
    except ValueError:
        pass
    if not (moment and route["started_at"] and route["completed_at"]
            and legacy.parse_timestamp(route["started_at"]) <= moment <= legacy.parse_timestamp(route["completed_at"])):
        raise ExtError(409, "Tuyến chưa bắt đầu hoặc đã kết thúc")
    with db.tx():
        if not db.one("SELECT 1 FROM gps_locations WHERE route_id = ? AND recorded_at = ?", (route_id, ts)):
            db.execute("INSERT INTO gps_locations(route_id, shipper_id, lat, lng, speed_kmh, recorded_at, created_at, accuracy_m) "
                       "VALUES (?,?,?,?,?,?,?,?)", (route_id, route["shipper_id"], lat, lng, speed, ts, now_iso(), accuracy_m))
            for s in route["stops"]:
                if (s["status"] == "COMPLETED" and not s["arrived_at"] and moment <= legacy.parse_timestamp(s["completed_at"])
                        and haversine_km(lat, lng, s["lat"], s["lng"]) * 1000 <= STOP_ARRIVAL_RADIUS_M):
                    db.execute("UPDATE route_stops SET arrived_at = ? WHERE route_id = ? AND order_id = ?", (ts, route_id, s["order_id"]))
    return {"ignored": False, "late": True, "route": get_route(db, route_id)}


def _past_via(route: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    trip = legacy.get_trip(route["trip_id"])
    e = next_order_eta(trip.get("stop_etas") or []) if trip else None
    return e and {"next_stop": e["order_id"], "updated_eta_min": e["eta_min"], "delay_risk": e["delay_risk"], "km": e["distance_km"]}


def route_gpx(db: ExtDB, route_id: int) -> str:
    if not db.one("SELECT 1 FROM routes WHERE route_id = ?", (route_id,)):
        raise ExtError(404, "Không tìm thấy tuyến")
    rows = db.all("SELECT lat, lng, recorded_at FROM gps_locations WHERE route_id = ?", (route_id,))
    if not rows:
        raise ExtError(404, "Tuyến này chưa có điểm GPS nào")
    points = sorted((legacy.parse_timestamp(r["recorded_at"]).astimezone(timezone.utc), r["lat"], r["lng"]) for r in rows)
    body = "".join(f'<trkpt lat="{lat}" lon="{lng}"><time>{at.isoformat(timespec="seconds").replace("+00:00", "Z")}</time></trkpt>\n'
                   for at, lat, lng in points)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="logistics-eta" '
            f'xmlns="http://www.topografix.com/GPX/1/1"><trk><name>route-{route_id}</name><trkseg>\n{body}</trkseg></trk></gpx>\n')


def sync_after_gps(db: ExtDB, route: Dict[str, Any], resp, lat: float, lng: float, speed, ts: str,
                   accuracy_m: Optional[float] = None) -> None:
    route_id = route["route_id"]
    db.execute("INSERT INTO gps_locations(route_id, shipper_id, lat, lng, speed_kmh, recorded_at, created_at, "
               "accuracy_m) VALUES (?,?,?,?,?,?,?,?)",
               (route_id, route["shipper_id"], lat, lng, speed, ts, now_iso(), accuracy_m))

    arrived = set(resp.arrived_stops)
    for s in route["stops"]:
        if s["status"] == "PENDING" and s["order_code"] in arrived and not s.get("arrived_at"):
            db.execute("UPDATE route_stops SET arrived_at = ? WHERE route_id = ? AND order_id = ?",
                       (ts, route_id, s["order_id"]))
    done_codes = set(resp.completed_stops)

    past = _past_via(route)
    next_code = past["next_stop"] if past else resp.next_stop_id if resp.next_stop_id and resp.next_stop_id != "FINISHED" else None
    eta_min, km, risk = ((past["updated_eta_min"], past["km"], past["delay_risk"]) if past
                         else (resp.updated_eta_min, resp.remaining_distance_km, resp.delay_risk))
    next_order = next((s for s in route["stops"] if s["order_code"] == next_code and s["status"] == "PENDING"), None)
    confidence = resp.eta_explanation.confidence if resp.eta_explanation else None
    db.execute("INSERT INTO eta_logs(route_id, order_id, eta_min, remaining_km, delay_risk, source, confidence, recorded_at) "
               "VALUES (?,?,?,?,?,?,?,?)",
               (route_id, next_order["order_id"] if next_order else None, eta_min, km, risk, resp.source, confidence, ts))

    if next_order:
        update_alert(db, route_id, next_order, eta_min, ts,
                     risk if past else _risk_level(db, route, resp, lat, lng, speed, ts, next_order, done_codes))
    _update_later_stop_alerts(db, route, next_code, ts)
    finish_route_if_done(db, route_id, route["shipper_id"])


def _update_later_stop_alerts(db: ExtDB, route: Dict[str, Any], next_code: Optional[str], ts: str) -> None:
    trip = legacy.get_trip(route["trip_id"]) if route.get("trip_id") else None
    etas = {e["order_id"]: e for e in trip_etas(trip, route["stops"])}
    handled, opened = set(), []
    for s in upcoming_stops(route, trip):
        e = etas.get(s["order_code"])
        if e and s["order_code"] != next_code:
            handled.add(s["order_id"])
            update_alert(db, route["route_id"], s, e["eta_min"], ts, e["delay_risk"], defer=opened)
    for s in route["stops"]:
        if s["order_id"] not in handled and s["order_code"] != next_code:
            resolve_alerts(db, s["order_id"])
    send_alert_notifications(db, opened)


_HISTORY_POINTS = 400


def _gps_history_features(db: ExtDB, route: Dict[str, Any], lat: float, lng: float, now) -> Dict[str, float]:
    try:
        rows = db.all("SELECT lat, lng, recorded_at FROM gps_locations WHERE route_id = ? "
                      "ORDER BY gps_id DESC LIMIT ?", (route["route_id"], _HISTORY_POINTS))[::-1]
        history = [(legacy.parse_timestamp(r["recorded_at"]), r["lat"], r["lng"]) for r in rows]
        trip = legacy.get_trip(route["trip_id"]) if route.get("trip_id") else None
        geometry = (trip or {}).get("planned_geometry") or {}
        planned = [(c[1], c[0]) for c in geometry.get("coordinates") or []] if geometry.get("type") == "LineString" else None
        return risk_model.gps_history_features(history, lat, lng, now, planned)
    except Exception:  # noqa: BLE001
        logger.exception("Không tính được đặc trưng lịch sử GPS cho tuyến %s", route.get("route_id"))
        return {}


def _risk_level(db: ExtDB, route: Dict[str, Any], resp, lat: float, lng: float, speed, ts: str,
                next_order: Dict[str, Any], done_codes) -> str:
    if not risk_model.enabled() or not next_order["deadline"]:
        return resp.delay_risk
    now = legacy.parse_timestamp(ts)
    local = now.astimezone(timezone(timedelta(hours=7)))
    n_rem = sum(1 for s in upcoming_stops(route) if s["order_code"] not in done_codes)
    return risk_model.adjusted_level(resp.delay_risk, eta_min=resp.updated_eta_min, dist_km=resp.remaining_distance_km,
                                     speed_kmh=speed, hour=local.hour + local.minute / 60, n_rem=n_rem,
                                     slow_warning=resp.traffic_delay_warning, now=now,
                                     deadline=legacy.parse_timestamp(next_order["deadline"]),
                                     history_features=_gps_history_features(db, route, lat, lng, now))
