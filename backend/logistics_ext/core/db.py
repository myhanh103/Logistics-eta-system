"""SQLite riêng cho phần mở rộng (13 bảng theo ERD + vehicles/reopt_suggestions bổ sung sau audit
12/2026). Không đụng tới trips.db của hệ thống cũ."""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

DEFAULT_DB = Path(__file__).resolve().parent / "data" / "logistics_ext.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS roles (
  role_id INTEGER PRIMARY KEY AUTOINCREMENT,
  role_name TEXT NOT NULL UNIQUE CHECK (role_name IN ('admin','staff','manager','shipper','customer'))
);
CREATE TABLE IF NOT EXISTS users (
  user_id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role_id INTEGER NOT NULL REFERENCES roles(role_id),
  full_name TEXT NOT NULL,
  phone TEXT,
  is_active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customers (
  customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL UNIQUE REFERENCES users(user_id),
  address TEXT,
  lat REAL CHECK (lat IS NULL OR (lat BETWEEN -90 AND 90)),
  lng REAL CHECK (lng IS NULL OR (lng BETWEEN -180 AND 180))
);
CREATE TABLE IF NOT EXISTS shippers (
  shipper_id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL UNIQUE REFERENCES users(user_id),
  vehicle_id TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'AVAILABLE' CHECK (status IN ('AVAILABLE','BUSY'))
);
-- Fleet management (audit 12/2026, P1): vehicle_id ở bảng shippers chỉ là mã xe tự khai khi
-- đăng ký, không có thực thể xe thật để quản lý (loại xe, tải trọng, tình trạng bảo trì...).
-- Bảng này là nguồn dữ liệu xe thật, độc lập, nhân viên gán cho shipper qua assigned_shipper_id.
CREATE TABLE IF NOT EXISTS vehicles (
  vehicle_id INTEGER PRIMARY KEY AUTOINCREMENT,
  plate_number TEXT NOT NULL UNIQUE,
  vehicle_type TEXT NOT NULL CHECK (vehicle_type IN ('MOTORBIKE','VAN','TRUCK')),
  capacity_kg REAL CHECK (capacity_kg IS NULL OR capacity_kg >= 0),
  status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','MAINTENANCE','INACTIVE')),
  assigned_shipper_id INTEGER UNIQUE REFERENCES shippers(shipper_id),
  note TEXT,
  created_at TEXT NOT NULL
);
-- "Chọn tuyến theo biển báo" (audit 12/2026): hệ thống không build lại OSRM với profile xe tải
-- riêng (cần Docker + dữ liệu bản đồ, không kiểm thử được ở đây) nên dùng khu vực cấm/giới hạn
-- tự khai (mô phỏng biển báo cấm tải thực tế) — kiểm tra điểm giao có nằm trong vùng cấm theo
-- loại xe hay không bằng khoảng cách Haversine tới tâm vùng, không cần gọi OSRM.
CREATE TABLE IF NOT EXISTS restricted_zones (
  zone_id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  vehicle_types TEXT NOT NULL,
  center_lat REAL NOT NULL CHECK (center_lat BETWEEN -90 AND 90),
  center_lng REAL NOT NULL CHECK (center_lng BETWEEN -180 AND 180),
  radius_m REAL NOT NULL CHECK (radius_m > 0),
  note TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
  order_id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_code TEXT UNIQUE,
  customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
  status TEXT NOT NULL DEFAULT 'NEW' CHECK (status IN
    ('NEW','CONFIRMED','ASSIGNED','IN_DELIVERY','DELIVERED','FAILED','CANCELLED')),
  delivery_address TEXT NOT NULL,
  lat REAL NOT NULL CHECK (lat BETWEEN -90 AND 90),
  lng REAL NOT NULL CHECK (lng BETWEEN -180 AND 180),
  deadline TEXT,
  service_s REAL NOT NULL DEFAULT 120 CHECK (service_s >= 0),
  note TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS order_details (
  detail_id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE CASCADE,
  item_name TEXT NOT NULL,
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  weight_kg REAL NOT NULL DEFAULT 0 CHECK (weight_kg >= 0)
);
CREATE TABLE IF NOT EXISTS routes (
  route_id INTEGER PRIMARY KEY AUTOINCREMENT,
  shipper_id INTEGER NOT NULL REFERENCES shippers(shipper_id),
  trip_id TEXT UNIQUE,
  depot_lat REAL NOT NULL,
  depot_lng REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'PLANNED' CHECK (status IN ('PLANNED','IN_PROGRESS','COMPLETED','CANCELLED')),
  optimized INTEGER NOT NULL DEFAULT 0,
  created_by INTEGER REFERENCES users(user_id),
  created_at TEXT NOT NULL,
  started_at TEXT,
  completed_at TEXT
);
CREATE TABLE IF NOT EXISTS route_stops (
  stop_id INTEGER PRIMARY KEY AUTOINCREMENT,
  route_id INTEGER NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
  order_id INTEGER NOT NULL REFERENCES orders(order_id),
  seq INTEGER NOT NULL CHECK (seq >= 1),
  status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','COMPLETED','FAILED','CANCELLED')),
  completed_at TEXT,
  UNIQUE (route_id, order_id),
  UNIQUE (route_id, seq)
);
CREATE TABLE IF NOT EXISTS delivery_progress (
  progress_id INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id INTEGER NOT NULL REFERENCES orders(order_id) ON DELETE CASCADE,
  status TEXT NOT NULL,
  note TEXT,
  actor_user_id INTEGER REFERENCES users(user_id),
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gps_locations (
  gps_id INTEGER PRIMARY KEY AUTOINCREMENT,
  route_id INTEGER NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
  shipper_id INTEGER NOT NULL REFERENCES shippers(shipper_id),
  lat REAL NOT NULL,
  lng REAL NOT NULL,
  speed_kmh REAL,
  recorded_at TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS eta_logs (
  eta_id INTEGER PRIMARY KEY AUTOINCREMENT,
  route_id INTEGER NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
  order_id INTEGER REFERENCES orders(order_id),
  eta_min REAL NOT NULL,
  remaining_km REAL,
  delay_risk TEXT NOT NULL CHECK (delay_risk IN ('on_time','at_risk','late')),
  source TEXT,
  confidence TEXT,
  recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS delay_alerts (
  alert_id INTEGER PRIMARY KEY AUTOINCREMENT,
  route_id INTEGER NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
  order_id INTEGER NOT NULL REFERENCES orders(order_id),
  level TEXT NOT NULL CHECK (level IN ('at_risk','late')),
  eta_min REAL,
  slack_min REAL,
  deadline TEXT,
  status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','RESOLVED')),
  created_at TEXT NOT NULL,
  resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS notifications (
  notification_id INTEGER PRIMARY KEY AUTOINCREMENT,
  recipient_user_id INTEGER NOT NULL REFERENCES users(user_id),
  type TEXT NOT NULL,
  title TEXT NOT NULL,
  message TEXT NOT NULL,
  order_id INTEGER REFERENCES orders(order_id),
  is_read INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  delivered_at TEXT
);
CREATE TABLE IF NOT EXISTS idempotency_keys (
  scope TEXT NOT NULL,
  key TEXT NOT NULL,
  user_id INTEGER NOT NULL,
  resource_id INTEGER,
  created_at TEXT NOT NULL,
  PRIMARY KEY (scope, key, user_id)
);
CREATE TABLE IF NOT EXISTS reopt_suggestions (
  suggestion_id INTEGER PRIMARY KEY AUTOINCREMENT,
  route_id INTEGER NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
  trigger TEXT NOT NULL,
  current_sequence TEXT NOT NULL,
  proposed_sequence TEXT NOT NULL,
  improvement_s REAL,
  reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','APPROVED','REJECTED')),
  created_at TEXT NOT NULL,
  decided_at TEXT,
  decided_by INTEGER REFERENCES users(user_id)
);
CREATE TABLE IF NOT EXISTS audit_log (
  audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
  actor_user_id INTEGER REFERENCES users(user_id),
  action TEXT NOT NULL,
  entity_type TEXT NOT NULL,
  entity_id INTEGER,
  detail TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exceptions (
  exception_id INTEGER PRIMARY KEY AUTOINCREMENT,
  route_id INTEGER NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
  order_id INTEGER REFERENCES orders(order_id),
  category TEXT NOT NULL CHECK (category IN (
    'VEHICLE_BREAKDOWN','GPS_LOST','WRONG_ADDRESS','CUSTOMER_UNAVAILABLE',
    'CAPACITY_VIOLATION','MISSED_WINDOW','OTHER'
  )),
  note TEXT,
  status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','RESOLVED')),
  created_by INTEGER REFERENCES users(user_id),
  created_at TEXT NOT NULL,
  resolved_at TEXT,
  resolved_by INTEGER REFERENCES users(user_id)
);
CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_routes_shipper ON routes(shipper_id);
CREATE INDEX IF NOT EXISTS idx_gps_route ON gps_locations(route_id, recorded_at);
CREATE INDEX IF NOT EXISTS idx_eta_route ON eta_logs(route_id, recorded_at);
CREATE INDEX IF NOT EXISTS idx_alert_order ON delay_alerts(order_id, status);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(recipient_user_id, is_read);
CREATE INDEX IF NOT EXISTS idx_reopt_route ON reopt_suggestions(route_id, status);
CREATE INDEX IF NOT EXISTS idx_exceptions_route ON exceptions(route_id, status);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_log(actor_user_id, created_at);
"""

# "manager" (audit 12/2026): vai trò quản lý cấp trên, CÙNG quyền với "staff" trong mọi
# require(*STAFF) hiện có (xem api/deps.py: STAFF) — v1 chỉ thêm một role riêng để phân biệt
# danh tính/nhãn trong audit_log và danh sách người dùng, CHƯA tách quyền hạn cụ thể nào khỏi
# staff (chưa có yêu cầu nghiệp vụ rõ ràng nào cần quyền riêng — không bịa thêm, xem Rule 16).
# Không thêm role "driver" tách khỏi "shipper": trong toàn bộ logistics_ext, "shipper" CHÍNH LÀ
# tài xế (có bảng shippers riêng: vehicle_id, status, luồng duyệt tài khoản; sở hữu tuyến qua
# shipper_id/shipper_user_id; ~15 chỗ so sánh trực tiếp user["role"] == "shipper" để giới hạn
# quyền theo sở hữu ở orders.py/routes.py/exceptions.py/simulation.py/accounts.py). Tách "driver"
# khỏi "shipper" mà không có quy tắc nghiệp vụ nào định nghĩa chúng khác nhau ở đâu sẽ chỉ là đổi
# tên có rủi ro (driver dễ bị bỏ sót ở một trong các chỗ so sánh trên, gây lộ quyền) — để lại cho
# một đợt sau khi có yêu cầu cụ thể.
ROLES = ("admin", "staff", "manager", "shipper", "customer")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ExtDB:
    def __init__(self, path: Optional[str] = None):
        path = path or os.environ.get("EXT_DB_PATH") or str(DEFAULT_DB)
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)
        for role in ROLES:
            self._conn.execute("INSERT OR IGNORE INTO roles(role_name) VALUES (?)", (role,))
        try:  # di trú nhẹ cho DB đã tạo trước khi có cột delivered_at (hàng đợi thông báo)
            self._conn.execute("ALTER TABLE notifications ADD COLUMN delivered_at TEXT")
        except sqlite3.OperationalError:
            pass  # cột đã tồn tại
        try:  # di trú nhẹ cho DB đã tạo trước khi có cột last_reopt_at (chặn tính lại quá dồn dập)
            self._conn.execute("ALTER TABLE routes ADD COLUMN last_reopt_at TEXT")
        except sqlite3.OperationalError:
            pass  # cột đã tồn tại

    @contextmanager
    def tx(self):
        """Giao dịch nguyên tử: lỗi thì hoàn tác toàn bộ."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, tuple(params))

    def one(self, sql: str, params: Iterable[Any] = ()) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(sql, tuple(params)).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, params: Iterable[Any] = ()) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(params)).fetchall()]

    def close(self) -> None:
        with self._lock:
            self._conn.close()


_db: Optional[ExtDB] = None
_db_lock = threading.Lock()


def get_db() -> ExtDB:
    global _db
    with _db_lock:
        if _db is None:
            _db = ExtDB()
        return _db


def reset_db(path: Optional[str] = None) -> ExtDB:
    """Dùng trong test: đóng DB cũ và mở DB mới."""
    global _db
    with _db_lock:
        if _db is not None:
            _db.close()
        _db = ExtDB(path)
        return _db
