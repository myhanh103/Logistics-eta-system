from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from logistics.features.tracking import eta_gateway as legacy
from logistics.core.db import ExtDB
from logistics.features.analytics.kpi_service import first_day

CAUSES = {"start": "Xuất phát muộn", "dwell": "Giao lâu ở điểm trước", "added": "Thêm đơn giữa chuyến", "travel": "Đường chậm hơn dự báo",
          "plan": "Kế hoạch không đủ thời gian hoặc thiếu dữ liệu"}


def _min(a: datetime, b: datetime) -> float:
    return (a - b).total_seconds() / 60.0


def _explain(stop, before: List[Dict[str, Any]], route, legs: Dict[int, Dict[str, Any]], added: Dict[int, str]) -> Dict[str, Any]:
    ts = legacy.parse_timestamp
    late = _min(ts(stop["completed_at"]), ts(stop["deadline"]))
    found = dict.fromkeys(CAUSES, 0.0)
    if route["started_at"]:
        found["start"] = _min(ts(route["started_at"]), ts(route["created_at"]))
    for s in before:
        if s["order_id"] in added:
            found["added"] += _min(ts(s["completed_at"]), ts(s["arrived_at"])) if s["arrived_at"] else s["service_s"] / 60
        elif s["arrived_at"]:
            found["dwell"] += max(0.0, _min(ts(s["completed_at"]), ts(s["arrived_at"])) - s["service_s"] / 60)
    for s in [*before, stop]:
        first = legs.get(s["order_id"])
        if first and s["arrived_at"]:
            found["travel"] += max(0.0, _min(ts(s["arrived_at"]), ts(first["recorded_at"]) + timedelta(minutes=first["eta_min"])))
    left, parts = late, {}
    for cause in ("start", "added", "dwell", "travel"):
        parts[cause] = min(left, max(0.0, found[cause]))
        left -= parts[cause]
    parts["plan"] = left
    main = max(parts, key=parts.get)
    return {"late_min": round(late, 1), "parts": {k: round(v, 1) for k, v in parts.items() if v >= 0.05}, "main": main,
            "main_label": CAUSES[main]}


def delay_causes(db: ExtDB, days: int = 7) -> Dict[str, Any]:
    since = first_day(days).astimezone(timezone.utc).isoformat(timespec="seconds")
    rows = db.all("SELECT rs.route_id, rs.order_id, rs.status, rs.completed_at, rs.arrived_at, o.order_code, o.deadline, o.service_s "
                  "FROM route_stops rs JOIN orders o ON o.order_id = rs.order_id WHERE rs.completed_at IS NOT NULL AND "
                  "rs.status IN ('COMPLETED','FAILED') AND rs.route_id IN (SELECT route_id FROM route_stops WHERE completed_at >= ?) "
                  "ORDER BY rs.route_id, rs.completed_at", (since,))
    by_route: Dict[int, List[Dict[str, Any]]] = {}
    for r in rows:
        by_route.setdefault(r["route_id"], []).append(r)
    late = []
    for route_id, stops in by_route.items():
        targets = [i for i, s in enumerate(stops) if s["status"] == "COMPLETED" and s["deadline"] and s["completed_at"] >= since
                   and legacy.parse_timestamp(s["completed_at"]) > legacy.parse_timestamp(s["deadline"])]
        if not targets:
            continue
        route = db.one("SELECT r.created_at, r.started_at, u.full_name AS shipper_name FROM routes r JOIN shippers s "
                       "ON s.shipper_id = r.shipper_id JOIN users u ON u.user_id = s.user_id WHERE r.route_id = ?", (route_id,))
        legs: Dict[int, Dict[str, Any]] = {}
        for e in sorted(db.all("SELECT order_id, eta_min, recorded_at FROM eta_logs WHERE route_id = ? AND order_id IS NOT NULL "
                               "ORDER BY eta_id", (route_id,)), key=lambda e: legacy.parse_timestamp(e["recorded_at"])):
            legs.setdefault(e["order_id"], e)
        added = {a["order_id"]: a["at"] for a in db.all(
            "SELECT p.order_id, MAX(p.created_at) AS at FROM delivery_progress p JOIN route_stops rs ON rs.order_id = p.order_id "
            "WHERE rs.route_id = ? AND p.status = 'ASSIGNED' GROUP BY p.order_id", (route_id,))
            if route["started_at"] and a["at"] > route["started_at"]}
        for i in targets:
            late.append({"route_id": route_id, "order_id": stops[i]["order_id"], "order_code": stops[i]["order_code"],
                         "shipper_name": route["shipper_name"], "completed_at": stops[i]["completed_at"],
                         **_explain(stops[i], stops[:i], route, legs, added)})
    totals = {c: {"label": label, "orders": sum(x["main"] == c for x in late),
                  "minutes": round(sum(x["parts"].get(c, 0.0) for x in late), 1)} for c, label in CAUSES.items()}
    return {"days": days, "late_orders": len(late), "causes": [{"cause": c, **v} for c, v in totals.items()],
            "orders": sorted(late, key=lambda x: -x["late_min"])[:50]}
