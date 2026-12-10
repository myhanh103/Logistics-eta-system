"""
Lưu trạng thái chuyến đi (vị trí xe, điểm đã giao, ETA mới nhất).

Trạng thái được ghi vào SQLite nên khởi động lại backend không mất chuyến:
  - Mặc định: backend/data/trips.db (thư mục tự tạo, đã bỏ qua trong .gitignore)
  - Đổi bằng biến môi trường TRIP_DB_PATH (trong backend/.env; đường dẫn tương đối
    tính từ thư mục backend/),
    TRIP_DB_PATH=:memory: = chỉ giữ trong RAM (test dùng cách này).

Mỗi chuyến lưu nguyên dạng JSON trong một dòng của bảng trips; không cần
cài thêm thư viện (sqlite3 có sẵn trong Python).
"""

from __future__ import annotations

import copy
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from math import asin, cos, radians, sin, sqrt
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "trips.db"


def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2)**2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2)**2
    return R * 2 * asin(sqrt(a))


# Chuyến mẫu để demo trang "Theo dõi chuyến"; được tạo lại nếu không có trong DB
SAMPLE_TRIP = {
    "trip_id": "TRIP_101",
    "vehicle_id": "TRUCK_01",
    "status": "IN_TRANSIT",
    "depot": {"lat": 10.7691, "lng": 106.7064},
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

# Các chỉ số tính lại sau mỗi GPS; xóa khi đặt lại chuyến
_LIVE_FIELDS = ("eta_source", "remaining_total_distance_km", "eta_to_last_stop_min", "remaining_geometry")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TripStateStore:
    def __init__(self, db_path: Optional[str] = None):
        path = db_path or os.environ.get("TRIP_DB_PATH") or str(DEFAULT_DB_PATH)
        if path != ":memory:":
            # Đường dẫn tương đối tính từ thư mục backend/, không phụ thuộc nơi chạy uvicorn
            if not Path(path).is_absolute():
                path = str(DEFAULT_DB_PATH.parents[1] / path)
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
        # Bộ nhớ đệm: endpoint sửa trực tiếp dict của chuyến rồi gọi save()
        self._trips: Dict[str, Dict[str, Any]] = {
            trip_id: json.loads(data)
            for trip_id, data in self._db.execute("SELECT trip_id, data FROM trips")
        }
        if SAMPLE_TRIP["trip_id"] not in self._trips:
            self.save(copy.deepcopy(SAMPLE_TRIP))

    # ------------------------------------------------------------------
    # Khóa theo chuyến
    # ------------------------------------------------------------------
    def trip_lock(self, trip_id: str) -> threading.Lock:
        """
        Khóa riêng của một chuyến. Endpoint giữ khóa từ lúc đọc đến lúc save() để hai
        GPS (hoặc GPS và lệnh đặt lại) của cùng chuyến không xen vào nhau; các chuyến khác
        vẫn chạy song song.
        """
        with self._lock:
            lock = self._trip_locks.get(trip_id)
            if lock is None:
                lock = self._trip_locks[trip_id] = threading.Lock()
            return lock

    # ------------------------------------------------------------------
    # Đọc / ghi
    # ------------------------------------------------------------------
    def get_trip(self, trip_id: str) -> Optional[Dict[str, Any]]:
        return self._trips.get(trip_id)

    def save(self, trip: Dict[str, Any]) -> None:
        now = _now_iso()
        trip.setdefault("created_at", now)
        trip["updated_at"] = now
        with self._lock:
            self._trips[trip["trip_id"]] = trip
            self._db.execute(
                "INSERT INTO trips (trip_id, data, created_at, updated_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(trip_id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
                (trip["trip_id"], json.dumps(trip, ensure_ascii=False), trip["created_at"], now),
            )
            self._db.commit()

    def list_trips(self) -> List[Dict[str, Any]]:
        return sorted(self._trips.values(), key=lambda t: t.get("updated_at") or "", reverse=True)

    def delete_trip(self, trip_id: str) -> bool:
        with self._lock:
            existed = self._trips.pop(trip_id, None) is not None
            self._db.execute("DELETE FROM trips WHERE trip_id = ?", (trip_id,))
            self._db.commit()
        return existed

    # ------------------------------------------------------------------
    # Tạo / đặt lại chuyến
    # ------------------------------------------------------------------
    def create_trip(
        self,
        trip_id: str,
        vehicle_id: str,
        depot: Dict[str, float],
        stops: List[Dict[str, Any]],
        planned_geometry: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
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
        self.save(trip)
        return trip

    def reset_trip(self, trip_id: str) -> Optional[Dict[str, Any]]:
        """Đưa chuyến về lúc xuất phát (mọi điểm chưa giao) để chạy lại / phát lại."""
        trip = self.get_trip(trip_id)
        if not trip:
            return None
        for stop in trip["stops"]:
            stop["status"] = "PENDING"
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
        self.save(trip)
        return trip

    # ------------------------------------------------------------------
    # GPS
    # ------------------------------------------------------------------
    def process_gps_ping(
        self,
        trip_id: str,
        lat: float,
        lng: float,
        timestamp_str: str,
        device_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Cập nhật vị trí và điểm đã giao. Endpoint gọi save() sau khi tính xong ETA."""
        trip = self.get_trip(trip_id)
        if not trip:
            trip = {
                "trip_id": trip_id,
                "vehicle_id": device_id or "TRUCK_DEFAULT",
                "status": "IN_TRANSIT",
                "depot": {"lat": lat, "lng": lng},
                "stops": [
                    {"order_id": "ORD_NEXT", "lat": lat + 0.015, "lng": lng + 0.015, "status": "PENDING"}
                ],
                "last_location": None,
                "last_timestamp": None,
                "current_eta_min": 20.0,
                "remaining_distance_km": 3.0,
                "delay_risk": "on_time"
            }
            self._trips[trip_id] = trip

        # Chặn GPS trùng hoặc cũ timestamp (4.5.6)
        if trip["last_timestamp"]:
            try:
                new_dt = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                last_dt = datetime.fromisoformat(trip["last_timestamp"].replace('Z', '+00:00'))
                if new_dt <= last_dt:
                    raise ValueError("Tín hiệu GPS có timestamp cũ hoặc trùng lặp với thời gian trước đó")
            except ValueError as ve:
                if "timestamp cũ" in str(ve):
                    raise ve

        completed = []
        next_stop = None

        for stop in trip["stops"]:
            if stop["status"] == "COMPLETED":
                completed.append(stop["order_id"])
            elif stop["status"] == "PENDING":
                dist = haversine(lat, lng, stop["lat"], stop["lng"])
                if dist <= 0.15: # < 150m
                    stop["status"] = "COMPLETED"
                    completed.append(stop["order_id"])
                elif not next_stop:
                    next_stop = stop

        trip["last_location"] = {"lat": lat, "lng": lng}
        trip["last_timestamp"] = timestamp_str
        if trip["status"] == "PLANNED":
            trip["status"] = "IN_TRANSIT"
        if device_id:
            trip["vehicle_id"] = device_id

        return {
            "trip": trip,
            "completed_stops": completed,
            "next_stop": next_stop
        }


trip_state_service = TripStateStore()
