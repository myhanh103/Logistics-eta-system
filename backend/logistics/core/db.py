from __future__ import annotations

import logging
import os
import sqlite3
import threading
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from logistics.core.paths import database_path

DEFAULT_DB = database_path()

_logger = logging.getLogger("logistics")

SCHEMA = """
CREATE TABLE IF NOT EXISTS roles (
  role_id INTEGER PRIMARY KEY AUTOINCREMENT,
  role_name TEXT NOT NULL UNIQUE CHECK (role_name IN ('admin','manager','shipper','customer'))
);
CREATE TABLE IF NOT EXISTS users (
  user_id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role_id INTEGER NOT NULL REFERENCES roles(role_id),
  full_name TEXT NOT NULL,
  phone TEXT,
  is_active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  tokens_valid_after REAL NOT NULL DEFAULT 0,
  must_change_password INTEGER NOT NULL DEFAULT 0,
  pending_approval INTEGER NOT NULL DEFAULT 0,
  locked_by_admin INTEGER NOT NULL DEFAULT 0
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
  status TEXT NOT NULL DEFAULT 'AVAILABLE' CHECK (status IN ('AVAILABLE','BUSY')),
  shift_hours REAL NOT NULL DEFAULT 8 CHECK (shift_hours > 0 AND shift_hours <= 24),
  last_lat REAL,
  last_lng REAL,
  last_seen_at TEXT,
  accepting INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS depots (
  depot_id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  lat REAL NOT NULL CHECK (lat BETWEEN -90 AND 90),
  lng REAL NOT NULL CHECK (lng BETWEEN -180 AND 180),
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vehicles (
  vehicle_id INTEGER PRIMARY KEY AUTOINCREMENT,
  plate_number TEXT NOT NULL UNIQUE,
  vehicle_type TEXT NOT NULL CHECK (vehicle_type IN ('MOTORBIKE','VAN','TRUCK')),
  capacity_kg REAL CHECK (capacity_kg IS NULL OR capacity_kg >= 0),
  status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','MAINTENANCE','INACTIVE')),
  assigned_shipper_id INTEGER UNIQUE REFERENCES shippers(shipper_id),
  note TEXT,
  created_at TEXT NOT NULL,
  depot_id INTEGER REFERENCES depots(depot_id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS cost_rates (
  vehicle_type TEXT PRIMARY KEY CHECK (vehicle_type IN ('MOTORBIKE','VAN','TRUCK')),
  per_km REAL NOT NULL CHECK (per_km >= 0),
  per_hour REAL NOT NULL CHECK (per_hour >= 0),
  updated_at TEXT NOT NULL
);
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
  updated_at TEXT NOT NULL,
  delivery_code TEXT,
  address_status TEXT,
  address_note TEXT,
  ready_at TEXT,
  pickup_address TEXT,
  pickup_lat REAL CHECK (pickup_lat BETWEEN -90 AND 90),
  pickup_lng REAL CHECK (pickup_lng BETWEEN -180 AND 180),
  recipient_name TEXT,
  recipient_phone TEXT,
  route_choice TEXT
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
  completed_at TEXT,
  trip_no INTEGER NOT NULL DEFAULT 1,
  used_plate TEXT,
  used_vehicle_type TEXT,
  used_capacity_kg REAL
);
CREATE TABLE IF NOT EXISTS pickups (
  pickup_id INTEGER PRIMARY KEY AUTOINCREMENT,
  route_id INTEGER NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
  from_route_id INTEGER REFERENCES routes(route_id),
  lat REAL NOT NULL,
  lng REAL NOT NULL,
  confirmed_at TEXT,
  created_at TEXT NOT NULL,
  address TEXT
);
CREATE TABLE IF NOT EXISTS route_stops (
  stop_id INTEGER PRIMARY KEY AUTOINCREMENT,
  route_id INTEGER NOT NULL REFERENCES routes(route_id) ON DELETE CASCADE,
  order_id INTEGER NOT NULL REFERENCES orders(order_id),
  seq INTEGER NOT NULL CHECK (seq >= 1),
  status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','COMPLETED','FAILED','CANCELLED')),
  completed_at TEXT,
  arrived_at TEXT,
  delivered_distance_m REAL,
  pickup_id INTEGER REFERENCES pickups(pickup_id),
  via_done_at TEXT,
  code_verified INTEGER,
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
  created_at TEXT NOT NULL,
  accuracy_m REAL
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
  resolved_by INTEGER REFERENCES users(user_id),
  maintenance_vehicle_id INTEGER REFERENCES vehicles(vehicle_id)
);
CREATE TABLE IF NOT EXISTS dispatch_decisions (
  decision_id INTEGER PRIMARY KEY AUTOINCREMENT,
  status TEXT NOT NULL DEFAULT 'PROPOSED' CHECK (status IN ('PROPOSED','APPROVED','REJECTED')),
  input_snapshot TEXT NOT NULL,
  proposal TEXT NOT NULL,
  route_ids TEXT,
  created_by INTEGER REFERENCES users(user_id),
  created_at TEXT NOT NULL,
  decided_by INTEGER REFERENCES users(user_id),
  decided_at TEXT,
  kind TEXT NOT NULL DEFAULT 'ASSIGN',
  source_route_id INTEGER REFERENCES routes(route_id)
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

CHILD_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_details_order ON order_details(order_id);
CREATE INDEX IF NOT EXISTS idx_progress_order ON delivery_progress(order_id);
CREATE INDEX IF NOT EXISTS idx_stops_order ON route_stops(order_id);
CREATE INDEX IF NOT EXISTS idx_stops_pickup ON route_stops(pickup_id);
CREATE INDEX IF NOT EXISTS idx_alert_route ON delay_alerts(route_id, status);
CREATE INDEX IF NOT EXISTS idx_pickups_route ON pickups(route_id);
CREATE INDEX IF NOT EXISTS idx_gps_shipper ON gps_locations(shipper_id, created_at);
"""

ROLES = ("admin", "manager", "shipper", "customer")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ExtDB:
    def __init__(self, path: Optional[str] = None):
        path = path or os.environ.get("EXT_DB_PATH") or str(DEFAULT_DB)
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.RLock()
        self._pending_after_commit: Optional[List[Callable[[], None]]] = None
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.create_function("lower_vi", 1, lambda s: (s or "").lower(), deterministic=True)
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)
        self._merge_staff_into_manager()
        for role in ROLES:
            self._conn.execute("INSERT OR IGNORE INTO roles(role_name) VALUES (?)", (role,))
        try:
            self._conn.execute("ALTER TABLE notifications ADD COLUMN delivered_at TEXT")
        except sqlite3.OperationalError:
            pass
        try:
            self._conn.execute("ALTER TABLE routes ADD COLUMN last_reopt_at TEXT")
        except sqlite3.OperationalError:
            pass
        try:
            self._conn.execute("ALTER TABLE exceptions ADD COLUMN maintenance_vehicle_id INTEGER REFERENCES vehicles(vehicle_id)")
        except sqlite3.OperationalError:
            pass
        try:
            self._conn.execute("ALTER TABLE delivery_progress ADD COLUMN reason_code TEXT")
        except sqlite3.OperationalError:
            pass
        for table, col in (
                ("gps_locations", "accuracy_m REAL"),
                ("routes", "used_plate TEXT"), ("routes", "used_vehicle_type TEXT"), ("routes", "used_capacity_kg REAL"),
                ("users", "tokens_valid_after REAL NOT NULL DEFAULT 0"), ("users", "must_change_password INTEGER NOT NULL DEFAULT 0"),
                ("vehicles", "depot_id INTEGER REFERENCES depots(depot_id) ON DELETE SET NULL"),
                ("orders", "delivery_code TEXT"), ("orders", "address_status TEXT"), ("orders", "address_note TEXT"),
                ("route_stops", "pickup_id INTEGER REFERENCES pickups(pickup_id)"), ("route_stops", "code_verified INTEGER"), ("route_stops", "via_done_at TEXT"),
                ("orders", "ready_at TEXT"), ("routes", "trip_no INTEGER NOT NULL DEFAULT 1"),
                ("shippers", "shift_hours REAL NOT NULL DEFAULT 8 CHECK (shift_hours > 0 AND shift_hours <= 24)"),
                ("orders", "pickup_address TEXT"), ("orders", "pickup_lat REAL"), ("orders", "pickup_lng REAL"), ("orders", "route_choice TEXT"),
                ("shippers", "last_lat REAL"), ("shippers", "last_lng REAL"), ("shippers", "last_seen_at TEXT"), ("pickups", "address TEXT"),
                ("shippers", "accepting INTEGER NOT NULL DEFAULT 1"), ("orders", "recipient_name TEXT"), ("orders", "recipient_phone TEXT"),
                ("dispatch_decisions", "kind TEXT NOT NULL DEFAULT 'ASSIGN'"),
                ("dispatch_decisions", "source_route_id INTEGER REFERENCES routes(route_id)")):
            try:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
            except sqlite3.OperationalError:
                pass
        self._split_pending_from_locked()
        for col in ("arrived_at TEXT", "delivered_distance_m REAL"):
            try:
                self._conn.execute(f"ALTER TABLE route_stops ADD COLUMN {col}")
            except sqlite3.OperationalError:
                pass
        self._conn.executescript(CHILD_INDEXES)

    def _split_pending_from_locked(self) -> None:
        c = self._conn
        if "pending_approval" in {r["name"] for r in c.execute("PRAGMA table_info(users)")}:
            return
        c.execute("BEGIN IMMEDIATE")
        try:
            c.execute("ALTER TABLE users ADD COLUMN pending_approval INTEGER NOT NULL DEFAULT 0")
            c.execute("ALTER TABLE users ADD COLUMN locked_by_admin INTEGER NOT NULL DEFAULT 0")
            c.execute("UPDATE users SET locked_by_admin = 1 WHERE is_active = 0 AND 'USER_LOCKED' = (SELECT action FROM audit_log "
                      "WHERE entity_type = 'user' AND entity_id = users.user_id AND action IN ('USER_LOCKED','USER_UNLOCKED') "
                      "ORDER BY audit_id DESC LIMIT 1)")
            c.execute("""UPDATE users SET pending_approval = 1 WHERE is_active = 0 AND tokens_valid_after = 0
                AND EXISTS (SELECT 1 FROM shippers s WHERE s.user_id = users.user_id AND s.last_seen_at IS NULL
                    AND NOT EXISTS (SELECT 1 FROM routes r WHERE r.shipper_id = s.shipper_id)
                    AND NOT EXISTS (SELECT 1 FROM vehicles v WHERE v.assigned_shipper_id = s.shipper_id))
                AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.actor_user_id = users.user_id
                    OR (a.entity_type = 'user' AND a.entity_id = users.user_id))""")
            c.execute("COMMIT")
        except BaseException:
            c.execute("ROLLBACK")
            raise

    def _merge_staff_into_manager(self) -> None:
        c = self._conn
        ids = {r["role_name"]: r["role_id"] for r in c.execute("SELECT role_id, role_name FROM roles")}
        if "staff" not in ids:
            return
        if self.path != ":memory:":
            backup_path = f"{self.path}.truoc-gop-vai-tro.bak"
            if not Path(backup_path).exists():
                with closing(sqlite3.connect(backup_path)) as bak:
                    c.backup(bak)
        c.execute("PRAGMA foreign_keys = OFF")
        try:
            c.execute("BEGIN IMMEDIATE")
            if "manager" in ids:
                c.execute("UPDATE users SET role_id = ? WHERE role_id = ?", (ids["manager"], ids["staff"]))
                c.execute("DELETE FROM roles WHERE role_id = ?", (ids["staff"],))
            c.execute("CREATE TABLE roles_new (role_id INTEGER PRIMARY KEY AUTOINCREMENT, role_name TEXT NOT NULL UNIQUE "
                      "CHECK (role_name IN ('admin','manager','shipper','customer')))")
            c.execute("INSERT INTO roles_new SELECT role_id, CASE role_name WHEN 'staff' THEN 'manager' ELSE role_name END "
                      "FROM roles")
            c.execute("DROP TABLE roles")
            c.execute("ALTER TABLE roles_new RENAME TO roles")
            if c.execute("PRAGMA foreign_key_check").fetchone():
                raise sqlite3.IntegrityError("Gộp vai trò staff vào manager làm hỏng khoá ngoại")
            c.execute("COMMIT")
        except BaseException:
            if c.in_transaction:
                c.execute("ROLLBACK")
            raise
        finally:
            c.execute("PRAGMA foreign_keys = ON")
        _logger.info("Đã gộp vai trò 'staff' vào 'manager' trong %s", self.path)

    @contextmanager
    def tx(self):
        callbacks: Optional[List[Callable[[], None]]] = None
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            self._pending_after_commit = []
            try:
                yield self
            except BaseException:
                self._conn.execute("ROLLBACK")
                self._pending_after_commit = None
                raise
            else:
                self._conn.execute("COMMIT")
                callbacks, self._pending_after_commit = self._pending_after_commit, None
        for cb in callbacks or ():
            try:
                cb()
            except Exception:
                _logger.exception("Lỗi khi chạy after_commit callback")

    def after_commit(self, fn: Callable[[], None]) -> None:
        with self._lock:
            if self._pending_after_commit is not None:
                self._pending_after_commit.append(fn)
                return
        fn()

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
    global _db
    with _db_lock:
        if _db is not None:
            _db.close()
        _db = ExtDB(path)
        return _db
