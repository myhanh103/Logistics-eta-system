from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from logistics.core.db import ExtDB
from logistics.features.tracking.realtime_eta_service import parse_timestamp

MAX_GPS_POINTS = 2000


def _instant(value: Optional[str]) -> Optional[datetime]:
    return parse_timestamp(value).astimezone(timezone.utc) if value else None


def _text(moment: Optional[datetime]) -> Optional[str]:
    if moment is None:
        return None
    return moment.isoformat(timespec="milliseconds" if moment.microsecond else "seconds").replace("+00:00", "Z")


def _minutes(later: Optional[datetime], earlier: Optional[datetime]) -> Optional[float]:
    if later is None or earlier is None:
        return None
    return round((later - earlier).total_seconds() / 60, 1)


def _thin(points: List[Any]) -> List[Any]:
    if len(points) <= MAX_GPS_POINTS:
        return points
    step = (len(points) - 1) / (MAX_GPS_POINTS - 1)
    return [points[round(index * step)] for index in range(MAX_GPS_POINTS)]


def _in_order(rows: List[Dict[str, Any]], column: str) -> List[Any]:
    return sorted(((_instant(row.pop(column)), row) for row in rows), key=lambda item: item[0])


def _summary(stop: Dict[str, Any], alerts: List[Any]) -> Dict[str, Any]:
    first = next((moment for moment, alert in alerts if alert["order_code"] == stop["order_code"]), None)
    deadline = _instant(stop["deadline"])
    return {"order_code": stop["order_code"], "first_alert_at": _text(first), "lead_min": _minutes(deadline, first),
            "late_min": _minutes(_instant(stop["arrived_at"]), deadline)}


def route_replay(db: ExtDB, route_id: int) -> Dict[str, Any]:
    route = db.one("SELECT route_id, status, started_at, completed_at FROM routes WHERE route_id = ?", (route_id,))
    gps = _in_order(db.all("SELECT recorded_at, lat, lng, speed_kmh, accuracy_m FROM gps_locations WHERE route_id = ? ORDER BY gps_id",
                           (route_id,)), "recorded_at")
    eta = _in_order(db.all(
        "SELECT e.recorded_at, o.order_code, e.eta_min, e.remaining_km, e.delay_risk, e.source, e.confidence FROM eta_logs e "
        "LEFT JOIN orders o ON o.order_id = e.order_id WHERE e.route_id = ? ORDER BY e.eta_id", (route_id,)), "recorded_at")
    alerts = _in_order(db.all(
        "SELECT a.created_at, o.order_code, a.level, a.resolved_at, a.eta_min, a.slack_min FROM delay_alerts a "
        "JOIN orders o ON o.order_id = a.order_id WHERE a.route_id = ? ORDER BY a.alert_id", (route_id,)), "created_at")
    stops = db.all("SELECT o.order_code, rs.seq, o.lat, o.lng, rs.status, o.deadline, rs.arrived_at, rs.completed_at FROM route_stops rs "
                   "JOIN orders o ON o.order_id = rs.order_id WHERE rs.route_id = ? ORDER BY rs.seq, rs.order_id", (route_id,))
    moments = [moment for moment, _ in gps + eta]
    return {
        **route, "started_at": _text(_instant(route["started_at"])), "completed_at": _text(_instant(route["completed_at"])),
        "start": _text(min(moments, default=None)), "end": _text(max(moments, default=None)), "gps_total": len(gps),
        "gps": [{"t": _text(moment), **row} for moment, row in _thin(gps)],
        "eta": [{"t": _text(moment), **row} for moment, row in eta],
        "stops": [{**stop, **{name: _text(_instant(stop[name])) for name in ("deadline", "arrived_at", "completed_at")}} for stop in stops],
        "alerts": [{**row, "created_at": _text(moment), "resolved_at": _text(_instant(row["resolved_at"]))} for moment, row in alerts],
        "summary": [_summary(stop, alerts) for stop in stops],
    }
