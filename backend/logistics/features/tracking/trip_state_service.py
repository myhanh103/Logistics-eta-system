from __future__ import annotations

import copy
import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from math import cos, hypot, radians
from pathlib import Path
from typing import Any, Dict, List, Optional

from logistics.core.paths import BACKEND_DIR, STATE_DIR

from logistics.core.geo import EARTH_RADIUS_KM, haversine_km as haversine
from logistics.features.tracking.stop_rules import CO_LOCATED_STOPS_M, STOP_ARRIVAL_RADIUS_M

DEFAULT_DB_PATH = STATE_DIR / "trips.db"
VN_TZ = timezone(timedelta(hours=7))
MAX_FUTURE_TIMESTAMP_DRIFT = timedelta(minutes=5)


GPS_MAX_PLAUSIBLE_SPEED_KMH = 130.0
GPS_NOISE_ALLOWANCE_M = 50.0
GPS_REANCHOR_POINTS = 3
FIRST_PING_MAX_KM = 100.0


def _env_flag(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip() != "0"


class TripNotFoundError(Exception):
    pass


class TripCompletedError(Exception):
    pass


def _use_depot_on_first_ping() -> bool:
    return os.environ.get("USE_DEPOT_ON_FIRST_PING", "1").strip() != "0"


def _parse_utc_timestamp(value: str) -> tuple[datetime, bool]:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Timestamp GPS không hợp lệ")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    has_tz = dt.tzinfo is not None
    if not has_tz:
        dt = dt.replace(tzinfo=VN_TZ)
    try:
        return dt.astimezone(timezone.utc), has_tz
    except OverflowError:
        raise ValueError("Timestamp GPS nằm ngoài khoảng thời gian hợp lệ")


def _point_to_segment_m(
    plat: float, plng: float, alat: float, alng: float, blat: float, blng: float
) -> float:
    if alat == blat and alng == blng:
        return haversine(plat, plng, alat, alng) * 1000.0
    m_per_deg_lat = EARTH_RADIUS_KM * 1000.0 * 3.141592653589793 / 180.0
    m_per_deg_lng = m_per_deg_lat * cos(radians(plat))
    ax, ay = (alng - plng) * m_per_deg_lng, (alat - plat) * m_per_deg_lat
    bx, by = (blng - plng) * m_per_deg_lng, (blat - plat) * m_per_deg_lat
    dx, dy = bx - ax, by - ay
    len_sq = dx * dx + dy * dy
    if len_sq == 0.0:
        return hypot(ax, ay)
    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / len_sq))
    return hypot(ax + t * dx, ay + t * dy)


def _plausible_move(a: Dict[str, Any], b: Dict[str, Any], dt_s: float) -> bool:
    if dt_s <= 0:
        return False
    dist_m = haversine(a["lat"], a["lng"], b["lat"], b["lng"]) * 1000.0
    return max(0.0, dist_m - GPS_NOISE_ALLOWANCE_M) / dt_s * 3.6 <= GPS_MAX_PLAUSIBLE_SPEED_KMH


def _near_the_trip(trip: Dict[str, Any], lat: float, lng: float) -> bool:
    places = [p for p in (trip.get("depot"), *trip.get("stops", [])) if p]
    return not places or min(haversine(lat, lng, p["lat"], p["lng"]) for p in places) <= FIRST_PING_MAX_KM


def _gps_outlier_reason(trip: Dict[str, Any], lat: float, lng: float, new_dt: datetime) -> Optional[str]:
    if abs(lat) < 1e-6 and abs(lng) < 1e-6:
        return "gps_null_island"
    last_ts, last = trip.get("last_timestamp"), trip.get("last_location")
    if not last:
        return None
    new = {"lat": lat, "lng": lng, "timestamp": new_dt.isoformat()}
    if not last_ts:
        plausible = _near_the_trip(trip, lat, lng)
    else:
        plausible = _plausible_move(last, new, (new_dt - _parse_utc_timestamp(last_ts)[0]).total_seconds())
    if plausible:
        trip.pop("gps_rejected_recent", None)
        return None
    recent = list(trip.get("gps_rejected_recent") or [])
    if recent:
        prev = recent[-1]
        prev_dt, _ = _parse_utc_timestamp(prev["timestamp"])
        if not _plausible_move(prev, new, (new_dt - prev_dt).total_seconds()):
            recent = []
    recent.append(new)
    if len(recent) >= GPS_REANCHOR_POINTS:
        trip.pop("gps_rejected_recent", None)
        return None
    trip["gps_rejected_recent"] = recent
    return "gps_outlier_jump"


OPEN_STOP_STATUSES = ("PENDING", "ARRIVED")


def last_completed_stop(trip: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    last = None
    for stop in trip.get("stops", []):
        if stop.get("status") == "PENDING":
            break
        if stop.get("status") in ("COMPLETED", "ARRIVED"):
            last = stop
    return last


def eta_stops(trip: Dict[str, Any], lat: float, lng: float) -> List[Dict[str, Any]]:
    return [s for s in trip.get("stops", []) if s.get("status") == "PENDING" or (
        s.get("status") == "ARRIVED"
        and haversine(lat, lng, s["lat"], s["lng"]) * 1000.0 <= STOP_ARRIVAL_RADIUS_M)]


def invalidate_live_eta(trip: Dict[str, Any]) -> None:
    trip.pop("stop_etas", None)
    trip.pop("remaining_geometry", None)
    trip["eta_stale"] = True


def apply_stop_outcome(trip: Dict[str, Any], order_id: str, status: str, at: str) -> bool:
    changed = False
    for stop in trip.get("stops", []):
        if stop.get("order_id") == order_id and stop.get("status") in OPEN_STOP_STATUSES:
            stop["status"] = status
            if status != "CANCELLED":
                stop["completed_at"] = at
            changed = True
    if not any(s.get("status") in OPEN_STOP_STATUSES for s in trip.get("stops", [])):
        trip["status"] = "COMPLETED"
    return changed


def _still_at_previous_stop(lat: float, lng: float, stop: Dict[str, Any], anchor: Dict[str, Any]) -> bool:
    if haversine(stop["lat"], stop["lng"], anchor["lat"], anchor["lng"]) * 1000.0 <= CO_LOCATED_STOPS_M:
        return False
    return haversine(lat, lng, anchor["lat"], anchor["lng"]) < haversine(lat, lng, stop["lat"], stop["lng"])


SAMPLE_TRIP = {
    "trip_id": "TRIP_101",
    "vehicle_id": "TRUCK_01",
    "status": "IN_TRANSIT",
    "depot": {"lat": 10.7698, "lng": 106.7061},
    "stops": [
        {"order_id": "ORD_01", "lat": 10.7760, "lng": 106.7062, "status": "COMPLETED"},
        {"order_id": "ORD_02", "lat": 10.7843, "lng": 106.7064, "status": "PENDING"},
        {"order_id": "ORD_03", "lat": 10.8021, "lng": 106.6438, "status": "PENDING"}
    ],
    "last_location": {"lat": 10.7760, "lng": 106.7062},
    "last_timestamp": "2026-11-10T14:10:00Z",
    "current_eta_min": 18.0,
    "remaining_distance_km": 5.2,
    "delay_risk": "on_time"
}

_LIVE_FIELDS = ("eta_source", "remaining_total_distance_km", "eta_to_last_stop_min", "remaining_geometry",
                "eta_explanation", "gps_rejected_recent", "departed_at", "stop_etas", "eta_stale")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TripStateStore:
    def __init__(self, db_path: Optional[str] = None):
        path = db_path or os.environ.get("TRIP_DB_PATH") or str(DEFAULT_DB_PATH)
        if path != ":memory:":
            if not Path(path).is_absolute():
                path = str(BACKEND_DIR / path)
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db_path = path
        self._lock = threading.Lock()
        self._trip_locks: Dict[str, threading.Lock] = {}
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS trips ("
            " trip_id TEXT PRIMARY KEY, data TEXT NOT NULL,"
            " created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        self._db.commit()
        self._trips: Dict[str, Dict[str, Any]] = {
            trip_id: json.loads(data)
            for trip_id, data in self._db.execute("SELECT trip_id, data FROM trips")
        }
        if SAMPLE_TRIP["trip_id"] not in self._trips:
            self.save(copy.deepcopy(SAMPLE_TRIP))

    def trip_lock(self, trip_id: str) -> threading.Lock:
        with self._lock:
            lock = self._trip_locks.get(trip_id)
            if lock is None:
                lock = self._trip_locks[trip_id] = threading.Lock()
            return lock

    def _persist_locked(self, trip: Dict[str, Any]) -> None:
        now = _now_iso()
        trip.setdefault("created_at", now)
        trip["updated_at"] = now
        stored = copy.deepcopy(trip)
        self._trips[stored["trip_id"]] = stored
        self._db.execute(
            "INSERT INTO trips (trip_id, data, created_at, updated_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(trip_id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
            (stored["trip_id"], json.dumps(stored, ensure_ascii=False), stored["created_at"], now),
        )
        self._db.commit()

    def get_trip(self, trip_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            trip = self._trips.get(trip_id)
            return copy.deepcopy(trip) if trip is not None else None

    def get_trip_fields(self, trip_id: str, keys) -> Optional[Dict[str, Any]]:
        with self._lock:
            trip = self._trips.get(trip_id)
            return {k: trip.get(k) for k in keys} if trip is not None else None

    def save(self, trip: Dict[str, Any]) -> None:
        with self._lock:
            self._persist_locked(trip)

    def close(self) -> None:
        with self._lock:
            if getattr(self, "_db", None) is not None:
                self._db.close()
                self._db = None

    def list_trips(self) -> List[Dict[str, Any]]:
        with self._lock:
            trips = [copy.deepcopy(t) for t in self._trips.values()]
        return sorted(trips, key=lambda t: t.get("updated_at") or "", reverse=True)

    def delete_trip(self, trip_id: str) -> bool:
        with self._lock:
            existed = self._trips.pop(trip_id, None) is not None
            self._db.execute("DELETE FROM trips WHERE trip_id = ?", (trip_id,))
            self._db.commit()
        return existed

    def create_trip(
        self,
        trip_id: str,
        vehicle_id: str,
        depot: Dict[str, float],
        stops: List[Dict[str, Any]],
        planned_geometry: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        with self._lock:
            if trip_id in self._trips:
                raise KeyError(trip_id)
            trip = {
                "trip_id": trip_id,
                "vehicle_id": vehicle_id,
                "status": "PLANNED",
                "depot": dict(depot),
                "stops": [{**s, "status": "PENDING"} for s in stops],
                "last_location": dict(depot),
                "last_timestamp": None,
                "current_eta_min": 0.0,
                "remaining_distance_km": 0.0,
                "delay_risk": "on_time",
                "planned_geometry": planned_geometry,
            }
            self._persist_locked(trip)
            return copy.deepcopy(self._trips[trip_id])

    def reset_trip(self, trip_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            trip = self._trips.get(trip_id)
            if not trip:
                return None
            for stop in trip["stops"]:
                stop["status"] = "PENDING"
                stop.pop("completed_at", None)
                stop.pop("arrived_at", None)
            trip.update({
                "status": "PLANNED",
                "last_location": dict(trip["depot"]),
                "last_timestamp": None,
                "current_eta_min": 0.0,
                "remaining_distance_km": 0.0,
                "delay_risk": "on_time",
            })
            for field in _LIVE_FIELDS:
                trip.pop(field, None)
            self._persist_locked(trip)
            return copy.deepcopy(trip)

    def would_ignore(self, trip_id: str, lat: float, lng: float, timestamp_str: str) -> bool:
        trip = self.get_trip(trip_id)
        try:
            moment, _ = _parse_utc_timestamp(timestamp_str)
            if not trip or trip.get("last_timestamp") and moment <= _parse_utc_timestamp(trip["last_timestamp"])[0]:
                return True
        except ValueError:
            return True
        return _env_flag("GPS_OUTLIER_FILTER") and _gps_outlier_reason(trip, lat, lng, moment) is not None

    def process_gps_ping(
        self,
        trip_id: str,
        lat: float,
        lng: float,
        timestamp_str: str,
        device_id: Optional[str] = None
    ) -> Dict[str, Any]:
        new_dt, new_has_tz = _parse_utc_timestamp(timestamp_str)
        now_utc = datetime.now(timezone.utc)
        if new_dt > now_utc + MAX_FUTURE_TIMESTAMP_DRIFT:
            raise ValueError(
                f"Timestamp GPS vượt quá giờ máy chủ hơn {int(MAX_FUTURE_TIMESTAMP_DRIFT.total_seconds() // 60)} phút"
            )

        with self._lock:
            trip = self._trips.get(trip_id)
            if not trip:
                raise TripNotFoundError(f"Không tìm thấy chuyến đi có ID: {trip_id}")

            if trip.get("status") == "CANCELLED":
                raise TripCompletedError(f"Chuyến {trip_id} đã bị hủy, không nhận GPS")

            if trip.get("status") == "COMPLETED":
                completed = [s["order_id"] for s in trip["stops"] if s["status"] == "COMPLETED"]
                return {
                    "trip": copy.deepcopy(trip),
                    "completed_stops": completed,
                    "arrived_stops": [],
                    "next_stop": None,
                    "ignored": True,
                    "reason": "trip_completed",
                }

            if trip["last_timestamp"]:
                last_dt, _ = _parse_utc_timestamp(trip["last_timestamp"])
                if new_dt <= last_dt:
                    if not new_has_tz:
                        raise ValueError(
                            "Tín hiệu GPS không có múi giờ (quy ước UTC+7) có thời gian quy đổi UTC cũ hơn hoặc trùng với tín hiệu trước đó"
                        )
                    raise ValueError("Tín hiệu GPS có timestamp cũ hoặc trùng lặp với thời gian trước đó")

            if _env_flag("GPS_OUTLIER_FILTER"):
                reason = _gps_outlier_reason(trip, lat, lng, new_dt)
                if reason:
                    self._persist_locked(trip)
                    loc = trip.get("last_location") or {"lat": lat, "lng": lng}
                    pending = eta_stops(trip, loc["lat"], loc["lng"])
                    return {
                        "trip": copy.deepcopy(trip),
                        "completed_stops": [s["order_id"] for s in trip["stops"] if s["status"] == "COMPLETED"],
                        "arrived_stops": [s["order_id"] for s in trip["stops"] if s["status"] == "ARRIVED"],
                        "next_stop": copy.deepcopy(pending[0]) if pending else None,
                        "ignored": True,
                        "reason": reason,
                    }

            prev_loc = trip.get("last_location")
            has_prev_ping = prev_loc is not None and trip.get("last_timestamp") is not None
            use_segment = has_prev_ping or (prev_loc is not None and _use_depot_on_first_ping())
            disambiguate = _env_flag("STOP_ARRIVAL_DISAMBIGUATION")

            blocked_by_pending = False
            anchor = trip.get("depot")

            for stop in trip["stops"]:
                if stop["status"] in ("COMPLETED", "ARRIVED"):
                    anchor = stop
                elif stop["status"] == "PENDING" and not blocked_by_pending:
                    if use_segment:
                        dist_m = _point_to_segment_m(
                            stop["lat"], stop["lng"],
                            prev_loc["lat"], prev_loc["lng"],
                            lat, lng,
                        )
                    else:
                        dist_m = haversine(lat, lng, stop["lat"], stop["lng"]) * 1000.0
                    reached = dist_m <= STOP_ARRIVAL_RADIUS_M
                    if reached and disambiguate and anchor is not None:
                        reached = not _still_at_previous_stop(lat, lng, stop, anchor)
                    if reached:
                        stop["status"] = "ARRIVED"
                        stop["arrived_at"] = timestamp_str
                        anchor = stop
                        continue
                    blocked_by_pending = True

            trip["last_location"] = {"lat": lat, "lng": lng}
            trip["last_timestamp"] = timestamp_str
            depot = trip.get("depot")
            if (not trip.get("departed_at") and depot
                    and haversine(lat, lng, depot["lat"], depot["lng"]) * 1000.0 > STOP_ARRIVAL_RADIUS_M):
                trip["departed_at"] = timestamp_str
            if trip["status"] == "PLANNED":
                trip["status"] = "IN_TRANSIT"
            if device_id:
                trip["vehicle_id"] = device_id

            self._persist_locked(trip)

            remaining = eta_stops(trip, lat, lng)
            return {
                "trip": copy.deepcopy(trip),
                "completed_stops": [s["order_id"] for s in trip["stops"] if s["status"] == "COMPLETED"],
                "arrived_stops": [s["order_id"] for s in trip["stops"] if s["status"] == "ARRIVED"],
                "next_stop": copy.deepcopy(remaining[0]) if remaining else None,
            }

    def update_live_eta(
        self,
        trip_id: str,
        eta_res: Dict[str, Any],
        is_completed: bool,
    ) -> None:
        with self._lock:
            trip = self._trips.get(trip_id)
            if not trip:
                return
            trip["current_eta_min"] = eta_res["updated_eta_min"]
            trip["remaining_distance_km"] = eta_res["remaining_distance_km"]
            trip["delay_risk"] = eta_res["delay_risk"]
            trip["eta_source"] = eta_res["source"]
            trip["remaining_total_distance_km"] = eta_res["remaining_total_distance_km"]
            trip["eta_to_last_stop_min"] = eta_res["eta_to_last_stop_min"]
            trip["remaining_geometry"] = eta_res["remaining_geometry"]
            trip["eta_explanation"] = eta_res.get("eta_explanation")
            trip["stop_etas"] = eta_res.get("stop_etas")
            trip.pop("eta_stale", None)
            if is_completed:
                trip["status"] = "COMPLETED"
            self._persist_locked(trip)


trip_state_service = TripStateStore()
