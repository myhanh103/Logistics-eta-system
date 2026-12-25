import sqlite3

from delivery_flow import API
from fastapi.testclient import TestClient

from logistics.core import ratelimit
from logistics.core.db import ExtDB
from logistics.main import app

LOOKUPS = (
    ("order_details", "order_id = 1"), ("delivery_progress", "order_id = 1"), ("route_stops", "order_id = 1"),
    ("route_stops", "pickup_id = 1"), ("delay_alerts", "route_id = 1 AND status = 'OPEN'"), ("pickups", "route_id = 1"),
    ("gps_locations", "shipper_id = 1 AND created_at > '2026'"),
)


def test_spaces_around_the_name_do_not_reset_the_login_limit(client):
    ratelimit.login_limiter.reset()
    codes = [client.post(f"{API}/auth/login", json={"username": "kh1" + " " * i, "password": "sai-mat-khau"}).status_code
             for i in range(8)]
    assert codes == [401] * 5 + [429] * 3


def test_large_answers_are_compressed_and_small_ones_are_not():
    plain = TestClient(app)
    big = plain.get("/ext/common.js", headers={"Accept-Encoding": "gzip"})
    assert big.headers["content-encoding"] == "gzip" and "requireSession" in big.text
    assert "content-encoding" not in plain.get("/ext/common.js", headers={"Accept-Encoding": "identity"}).headers
    assert "content-encoding" not in plain.get("/health", headers={"Accept-Encoding": "gzip"}).headers


def _plans(db):
    return [" ".join(r["detail"] for r in db.all(f"EXPLAIN QUERY PLAN SELECT * FROM {t} WHERE {w}")) for t, w in LOOKUPS]


def test_child_tables_are_searched_by_index():
    assert [p for p in _plans(ExtDB(":memory:")) if "USING INDEX" not in p] == []


def test_indexes_are_added_to_an_existing_database_without_the_newer_columns(tmp_path):
    path = str(tmp_path / "cu.db")
    ExtDB(path)._conn.close()
    with sqlite3.connect(path) as raw:
        for name, in raw.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'idx_%'").fetchall():
            raw.execute(f"DROP INDEX {name}")
        raw.execute("ALTER TABLE route_stops DROP COLUMN pickup_id")
    raw.close()
    assert [p for p in _plans(ExtDB(path)) if "USING INDEX" not in p] == []
