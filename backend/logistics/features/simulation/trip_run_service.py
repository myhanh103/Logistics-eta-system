from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from logistics.features.tracking import eta_gateway as legacy
from logistics.core.db import ExtDB
from logistics.core.errors import ExtError

JAM_SPEED_KMH = 8.0
JAM_LENGTH_M = 1000.0
ROUTE_CHOICES = 200
assert JAM_SPEED_KMH < legacy.SLOW_SPEED_KMH


def _start_time(value: Optional[str]) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    try:
        return legacy.parse_timestamp(value)
    except ValueError:
        raise ExtError(422, "start_at phải theo định dạng ISO 8601")


def simulate_run(db: ExtDB, user: Dict[str, Any], trip_id: str, *, jam_at: Optional[float] = None,
                 start_at: Optional[str] = None) -> Dict[str, Any]:
    if user["role"] == "shipper":
        owner = db.one("SELECT s.user_id FROM routes r JOIN shippers s ON s.shipper_id = r.shipper_id "
                       "WHERE r.trip_id = ?", (trip_id,))
        if owner and owner["user_id"] != user["user_id"]:
            raise ExtError(403, "Tuyến này không thuộc về bạn")
    trip = legacy.get_trip(trip_id)
    if not trip:
        raise ExtError(404, f"Không tìm thấy chuyến {trip_id}")
    stops = [{**s, "status": "PENDING"} for s in trip["stops"] if s["status"] != "CANCELLED"]
    if not stops:
        raise ExtError(409, "Chuyến không còn điểm giao nào để mô phỏng")

    start = _start_time(start_at)
    bike = db.one("SELECT v.vehicle_type FROM routes r JOIN vehicles v ON v.assigned_shipper_id = r.shipper_id WHERE r.trip_id = ?",
                  (trip_id,))
    with legacy.vehicle_routing(bike and bike["vehicle_type"]):
        plan = legacy.forecast_run(trip["depot"], stops, start)
    points, service = plan["points"], plan["service_min"]
    if not points:
        raise ExtError(409, "Kho và điểm giao trùng nhau, không có đường để mô phỏng")
    eta0 = [e["eta_min"] for e in plan["stop_etas"]]
    codes = [s["order_id"] for s in stops]

    leg_m, leg = [0.0] * len(stops), 0
    for p in points:
        if leg < len(stops):
            leg_m[leg] += p["distance_m"]
        if p["stop_order_id"]:
            leg += 1
    total_m = sum(leg_m)
    leg_min = [max(0.0, eta0[i] - (eta0[i - 1] + service[i - 1] if i else 0.0)) for i in range(len(stops))]
    jam_from = None if jam_at is None else min(jam_at * total_m, max(0.0, total_m - JAM_LENGTH_M))

    frames, arrivals = [], []
    clock = done_m = in_leg_m = 0.0
    leg = 0

    def add(p, jammed=False, arrived=False):
        now = start + timedelta(minutes=clock)
        etas, late = [], 0
        ahead = legacy.SLOW_PENALTY_MIN if jammed else 0.0
        for i in range(leg, len(stops)):
            if i == leg:
                ahead += leg_min[i] * (1 - in_leg_m / leg_m[i] if leg_m[i] else 0.0)
            else:
                ahead += service[i - 1] + leg_min[i]
            risk = legacy.delay_risk(ahead, now, stops[i].get("deadline"))
            late += risk == "late"
            etas.append((ahead, risk))
        frames.append({
            "lat": p["lat"], "lng": p["lng"], "at": now.isoformat(), "progress": round(done_m / total_m, 4) if total_m else 1.0,
            "jammed": jammed, "arrived": arrived, "completed_stops": codes[:leg], "next_stop": codes[leg] if etas else None,
            "eta_next_min": round(etas[0][0], 1) if etas else 0.0, "eta_last_min": round(etas[-1][0], 1) if etas else 0.0,
            "remaining_km": round((total_m - done_m) / 1000, 2),
            "next_km": round(max(0.0, leg_m[leg] - in_leg_m) / 1000, 2) if etas else 0.0,
            "delay_risk": etas[0][1] if etas else "on_time", "late_stops": late,
        })

    for p in points:
        d = p["distance_m"]
        jammed = jam_from is not None and leg < len(stops) and jam_from <= done_m < jam_from + JAM_LENGTH_M
        if leg < len(stops):
            minutes = leg_min[leg] * d / leg_m[leg] if leg_m[leg] else 0.0
            clock += max(minutes, d / 1000 / JAM_SPEED_KMH * 60) if jammed else minutes
            in_leg_m += d
            done_m += d
        if p["stop_order_id"]:
            add(p, arrived=True)
            planned, actual = start + timedelta(minutes=eta0[leg]), start + timedelta(minutes=clock)
            deadline = stops[leg].get("deadline")
            arrivals.append({
                "order_id": codes[leg], "planned_at": planned.isoformat(), "simulated_at": actual.isoformat(),
                "delay_min": round(clock - eta0[leg], 1), "deadline": deadline,
                "late": bool(deadline) and actual > legacy.parse_timestamp(deadline)})
            clock += service[leg]
            leg, in_leg_m = leg + 1, 0.0
        add(p, jammed)

    return {
        "trip_id": trip_id, "simulated": True, "start_at": start.isoformat(), "source": plan["source"],
        "eta_explanation": plan["eta_explanation"], "total_km": round(total_m / 1000, 2),
        "jam": None if jam_from is None else {"from_km": round(jam_from / 1000, 2), "speed_kmh": JAM_SPEED_KMH,
                                              "length_km": min(JAM_LENGTH_M, total_m) / 1000},
        "frames": frames, "stops": arrivals,
    }


def routes_to_simulate(db: ExtDB) -> List[Dict[str, Any]]:
    rows = db.all("SELECT r.route_id, r.trip_id, r.status, r.created_at, r.started_at, u.full_name AS shipper_name, "
                  "SUM(rs.status != 'CANCELLED') AS stops FROM routes r JOIN shippers s ON s.shipper_id = r.shipper_id "
                  "JOIN users u ON u.user_id = s.user_id JOIN route_stops rs ON rs.route_id = r.route_id "
                  "WHERE r.trip_id IS NOT NULL AND r.status != 'CANCELLED' GROUP BY r.route_id HAVING stops > 0 "
                  "ORDER BY r.status = 'IN_PROGRESS' DESC, r.route_id DESC LIMIT ?", (ROUTE_CHOICES,))
    return [r for r in rows if legacy.get_trip(r["trip_id"])]
