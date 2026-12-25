from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from logistics.features.tracking import eta_gateway as legacy


def seconds_until(stamp: Optional[str], now: datetime) -> float:
    return max(0.0, (legacy.parse_timestamp(stamp) - now).total_seconds()) if stamp else 0.0


def with_waits(etas: Optional[List[Dict[str, Any]]], stops: List[Dict[str, Any]], now: datetime) -> List[Dict[str, Any]]:
    by_code = {e["order_id"]: e for e in etas or []}
    out: Dict[str, Dict[str, Any]] = {}
    pushed = 0.0
    for s in stops:
        opens = seconds_until(s.get("ready_at"), now) / 60 if s["status"] == "PENDING" else 0.0
        e = by_code.get(s["order_code"])
        if e is None:
            if opens and s.get("arrived_at"):
                pushed = max(pushed, opens)
            continue
        eta = e["eta_min"] + pushed
        wait = max(0.0, opens - eta)
        out[e["order_id"]] = {**e, "eta_min": round(eta, 1), "wait_min": round(wait, 1)}
        if pushed and s.get("deadline"):
            out[e["order_id"]]["delay_risk"] = legacy.delay_risk(eta, now, s["deadline"])
        pushed += wait
    return [out.get(e["order_id"], e) for e in etas or []]


def trip_etas(trip: Optional[Dict[str, Any]], stops: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not trip or not trip.get("stop_etas"):
        return []
    if not trip.get("last_timestamp") or not any(s.get("ready_at") for s in stops):
        return trip["stop_etas"]
    return with_waits(trip["stop_etas"], stops, legacy.parse_timestamp(trip["last_timestamp"]))
