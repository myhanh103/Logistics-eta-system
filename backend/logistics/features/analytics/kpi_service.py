from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from logistics.features.tracking import eta_gateway as legacy
from logistics.core.db import ExtDB
from logistics.features.analytics.eta_accuracy_service import eta_accuracy

_VN_TZ = timezone(timedelta(hours=7))
MIN_SAMPLE = 30


def _rate(part: float, whole: float) -> Optional[float]:
    return round(part / whole, 4) if whole else None


def _load(db: ExtDB, since: str) -> Dict[str, Any]:
    rows = db.all(
        "SELECT COALESCE(r.used_plate, v.plate_number) AS plate_number, COALESCE(r.used_vehicle_type, v.vehicle_type) AS vehicle_type, "
        "CASE WHEN r.used_plate IS NULL THEN v.capacity_kg ELSE r.used_capacity_kg END AS capacity, r.route_id, COALESCE(SUM(d.quantity * d.weight_kg), 0) AS kg "
        "FROM routes r LEFT JOIN vehicles v ON v.assigned_shipper_id = r.shipper_id "
        "JOIN route_stops rs ON rs.route_id = r.route_id AND rs.status != 'CANCELLED' "
        "LEFT JOIN order_details d ON d.order_id = rs.order_id "
        "WHERE r.started_at >= ? GROUP BY r.route_id HAVING capacity > 0 ORDER BY 1", (since,))
    vehicles: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        v = vehicles.setdefault(r["plate_number"], {"plate_number": r["plate_number"], "vehicle_type": r["vehicle_type"],
                                                    "routes": 0, "load_kg": 0.0, "capacity_kg": 0.0})
        v["routes"] += 1
        v["load_kg"] = round(v["load_kg"] + r["kg"], 2)
        v["capacity_kg"] += r["capacity"]
    total = lambda k: sum(v[k] for v in vehicles.values())  # noqa: E731
    return {"routes": len(rows), "rate": _rate(total("load_kg"), total("capacity_kg")),
            "vehicles": [{**v, "rate": _rate(v["load_kg"], v["capacity_kg"])} for v in vehicles.values()]}


def first_day(days: int) -> datetime:
    return datetime.now(_VN_TZ).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)


def kpi(db: ExtDB, days: int = 7) -> Dict[str, Any]:
    first = first_day(days)
    since = first.astimezone(timezone.utc).isoformat(timespec="seconds")
    stops = db.all("SELECT rs.route_id, rs.order_id, rs.status, rs.completed_at, o.deadline FROM route_stops rs "
                   "JOIN orders o ON o.order_id = rs.order_id "
                   "WHERE rs.status IN ('COMPLETED','FAILED') AND rs.completed_at >= ?", (since,))
    daily = {(first + timedelta(days=i)).date().isoformat(): {"delivered": 0, "failed": 0, "late": 0} for i in range(days)}
    delivered = failed = with_deadline = late = 0
    for s in stops:
        at = legacy.parse_timestamp(s["completed_at"])
        day = daily.get(at.astimezone(_VN_TZ).date().isoformat())
        if day is None:
            continue
        if s["status"] == "FAILED":
            failed += 1
            day["failed"] += 1
            continue
        delivered += 1
        day["delivered"] += 1
        if s["deadline"]:
            with_deadline += 1
            if at > legacy.parse_timestamp(s["deadline"]):
                late += 1
                day["late"] += 1
    reasons = db.all("SELECT COALESCE(reason_code, 'OTHER') AS reason, COUNT(*) AS count FROM delivery_progress "
                     "WHERE status = 'FAILED' AND created_at >= ? GROUP BY 1 ORDER BY 2 DESC, 1", (since,))
    logs = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(source = 'FALLBACK_HAVERSINE'), 0) AS fallback FROM eta_logs "
                  "WHERE recorded_at >= ?", (since,))
    decided = {r["status"]: r["n"] for r in db.all(
        "SELECT status, COUNT(*) AS n FROM dispatch_decisions WHERE kind = 'ASSIGN' AND created_at >= ? GROUP BY status", (since,))}
    accuracy = eta_accuracy(db, since=since)
    return {
        "days": days, "since": first.date().isoformat(), "min_sample": MIN_SAMPLE,
        "deliveries": {"delivered": delivered, "failed": failed, "success_rate": _rate(delivered, delivered + failed),
                       "with_deadline": with_deadline, "late": late,
                       "on_time_rate": _rate(with_deadline - late, with_deadline)},
        "failure_reasons": reasons,
        "eta": {"samples": accuracy["stops_with_eta"], "first": accuracy["first_eta"], "last": accuracy["last_eta"],
                "alerts": accuracy["alerts"]},
        "data_quality": {"eta_updates": logs["n"], "fallback_rate": _rate(logs["fallback"], logs["n"])},
        "dispatch": {"approved": decided.get("APPROVED", 0), "rejected": decided.get("REJECTED", 0),
                     "waiting": decided.get("PROPOSED", 0)},
        "load": _load(db, since),
        "daily": [{"date": d, **v} for d, v in daily.items()],
    }
