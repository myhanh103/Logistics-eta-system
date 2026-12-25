import logging
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from logistics import bootstrap
from logistics.features.tracking import eta_gateway as legacy
from logistics.core.backup import KEEP, backup_on_start
from logistics.core.db import ExtDB, get_db
from logistics.features.accounts import service as accounts
from logistics.features.simulation import simulation_service
from logistics.features.delivery_routes import reopt_service
from logistics.features.delivery_routes.routes_service import remaining_service_s
from delivery_flow import API, confirmed, iso, make_route

LEG_S = 480.0


def _equal_legs(_client, _origin, geo_stops):
    n = len(geo_stops) + 1
    m = [[0.0 if i == j else LEG_S for j in range(n)] for i in range(n)]
    return m, m


def _orders(client, world, n):
    return [confirmed(client, world, user=("kh1", "kh2")[i % 2], lat=10.779 + i * 0.004, lng=106.702 + i * 0.003)
            for i in range(n)]


def _running(client, world, orders):
    route = make_route(client, world, orders)
    assert client.post(f"{API}/routes/{route['route_id']}/start", headers=world["ship1"]).status_code == 200
    return route


def _gps(client, world, rid, ts, lat=10.7700, lng=106.6990):
    return client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"],
                       json={"lat": lat, "lng": lng, "speed_kmh": 20, "timestamp": ts})


def test_simulation_counts_service_time_at_each_stop(client, world, monkeypatch):
    monkeypatch.setattr(simulation_service, "matrices_from_osrm", _equal_legs)
    rid = make_route(client, world, _orders(client, world, 4))["route_id"]
    r = client.post(f"{API}/routes/{rid}/simulate", headers=world["nv1"],
                    json={"scenario": "vehicle_delay", "vehicle_delay_min": 0}).json()
    assert [s["eta_min"] for s in r["baseline"]["stops"]] == [8.0, 18.0, 28.0, 38.0]
    assert r["baseline"]["total_time_s"] == 4 * LEG_S + 4 * 120


def test_reopt_passes_service_time(client, world, monkeypatch):
    seen = []

    def spy(c, origin, geo):
        seen.append([g.service_s for g in geo])
        return _equal_legs(c, origin, geo)
    monkeypatch.setattr(reopt_service, "matrices_from_osrm", spy)
    rid = _running(client, world, _orders(client, world, 3))["route_id"]
    assert _gps(client, world, rid, iso(-5)).status_code == 200
    assert seen and seen[-1] == [120.0] * 3


def test_remaining_service_subtracts_time_already_spent():
    now = datetime(2026, 12, 22, 3, 0, tzinfo=timezone.utc)
    at = lambda s: (now - timedelta(seconds=s)).isoformat()  # noqa: E731
    assert remaining_service_s({"service_s": 120, "arrived_at": None}, now) == 120
    assert remaining_service_s({"service_s": 120, "arrived_at": at(50)}, now) == 70
    assert remaining_service_s({"service_s": 120, "arrived_at": at(500)}, now) == 0


def test_gps_lost_flag_in_monitor(client, world):
    planned = make_route(client, world, _orders(client, world, 1), shipper=1)["route_id"]
    rid = _running(client, world, _orders(client, world, 2))["route_id"]
    db = get_db()

    def flags():
        rows = {r["route_id"]: r for r in client.get(f"{API}/monitor", headers=world["nv1"]).json()}
        assert rows[planned]["gps_lost"] is False and rows[planned]["gps_silent_min"] is None
        one = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()
        assert one["gps_lost"] == rows[rid]["gps_lost"]
        return rows[rid]["gps_lost"]

    old = (datetime.now(timezone.utc) - timedelta(minutes=9)).isoformat()
    assert flags() is False
    db.execute("UPDATE routes SET started_at = ? WHERE route_id = ?", (old, rid))
    assert flags() is True
    assert _gps(client, world, rid, iso(-3)).status_code == 200
    assert flags() is False
    db.execute("UPDATE gps_locations SET created_at = ? WHERE route_id = ?", (old, rid))
    assert flags() is True


def test_failed_delivery_opens_exception_and_redeliver_closes_it(client, world):
    a, b = _orders(client, world, 2)
    rid = _running(client, world, [a, b])["route_id"]
    for o, code in ((a, "WRONG_ADDRESS"), (b, "REFUSED")):
        assert client.post(f"{API}/routes/{rid}/orders/{o['order_id']}/fail", headers=world["ship1"],
                           json={"reason_code": code}).status_code == 200
    rows = client.get(f"{API}/exceptions?status=OPEN", headers=world["nv1"]).json()
    assert [(e["order_id"], e["category"]) for e in rows] == [(a["order_id"], "WRONG_ADDRESS")]
    assert client.post(f"{API}/orders/{a['order_id']}/redeliver", headers=world["nv1"], json={}).status_code == 200
    assert client.get(f"{API}/exceptions?status=OPEN", headers=world["nv1"]).json() == []


def test_cannot_delete_trip_of_unfinished_route(client, world):
    route = make_route(client, world, _orders(client, world, 1))
    url = f"{API}/trips/{route['trip_id']}"
    assert client.delete(url, headers=world["nv1"]).status_code == 409
    assert client.post(f"{API}/routes/{route['route_id']}/cancel", headers=world["nv1"], json={"reason": "đổi xe"}).status_code == 200
    assert client.delete(url, headers=world["nv1"]).status_code == 204


def test_route_cancelled_while_gps_is_processed_writes_nothing(client, world, monkeypatch):
    rid = _running(client, world, _orders(client, world, 1))["route_id"]
    real = legacy.ingest_gps

    def slow(**kw):
        resp = real(**kw)
        client.post(f"{API}/routes/{rid}/cancel", headers=world["nv1"], json={"reason": "hủy giữa chừng"})
        return resp
    monkeypatch.setattr(legacy, "ingest_gps", slow)
    assert _gps(client, world, rid, iso(30)).status_code == 409
    for table in ("gps_locations", "eta_logs", "delay_alerts"):
        assert get_db().one(f"SELECT COUNT(*) AS n FROM {table} WHERE route_id = ?", (rid,))["n"] == 0


@pytest.mark.parametrize("how", ["cancel_order", "simulation"])
def test_removing_last_order_cancels_route_properly(client, world, how):
    a = _orders(client, world, 1)[0]
    rid = make_route(client, world, [a])["route_id"]
    if how == "cancel_order":
        r = client.post(f"{API}/orders/{a['order_id']}/cancel", headers=world["nv1"], json={"reason": "khách đổi ý"})
    else:
        r = client.post(f"{API}/routes/{rid}/simulate/apply", headers=world["nv1"],
                        json={"scenario": "remove_order", "remove_order_id": a["order_id"]})
    assert r.status_code == 200, r.text
    row = get_db().one("SELECT status, completed_at FROM routes WHERE route_id = ?", (rid,))
    assert row["status"] == "CANCELLED" and row["completed_at"]
    assert client.get(f"{API}/orders/{a['order_id']}", headers=world["nv1"]).json()["status"] == "CANCELLED"
    log = client.get(f"{API}/audit-log?entity_type=route&entity_id={rid}", headers=world["admin"]).json()
    assert "ROUTE_CANCELLED" in [x["action"] for x in log]


def _files(db, tmp_path):
    trips = tmp_path / "trips-goc.db"
    if not trips.exists():
        with sqlite3.connect(trips) as c:
            c.execute("CREATE TABLE trips (x)")
    return {"logistics_ext.db": db.path, "trips.db": str(trips)}


def test_backup_keeps_data_spacing_and_retention(tmp_path):
    db, folder = ExtDB(str(tmp_path / "goc.db")), tmp_path / "sao-luu"
    accounts.create_user(db, username="that", password="matkhau-123", role="admin", full_name="Thật")
    files, t0 = _files(db, tmp_path), datetime(2026, 12, 22, 8, 0)
    first = backup_on_start(db, folder, files, ["admin"], now=t0)
    assert {p.name for p in first.iterdir()} == {"logistics_ext.db", "trips.db"}
    restored = ExtDB(str(first / "logistics_ext.db"))
    assert restored.one("SELECT username FROM users")["username"] == "that"
    restored.close()
    assert backup_on_start(db, folder, files, ["admin"], now=t0 + timedelta(minutes=30)) is None
    for i in range(1, KEEP + 3):
        assert backup_on_start(db, folder, files, ["admin"], now=t0 + timedelta(hours=i))
    names = sorted(p.name for p in folder.iterdir())
    assert len(names) == KEEP and first.name not in names
    db.close()


def test_fresh_db_is_not_backed_up_and_points_to_old_backup(tmp_path, caplog):
    db, folder = ExtDB(str(tmp_path / "moi.db")), tmp_path / "sao-luu"
    accounts.create_user(db, username="admin", password="12345678", role="admin", full_name="Mẫu")
    (folder / "2026-12-20_080000").mkdir(parents=True)
    with caplog.at_level(logging.WARNING, logger="logistics"):
        assert backup_on_start(db, folder, _files(db, tmp_path), ["admin"]) is None
    assert "2026-12-20_080000" in caplog.text and [p.name for p in folder.iterdir()] == ["2026-12-20_080000"]
    db.close()


def test_backup_failure_does_not_stop_startup(monkeypatch, tmp_path, caplog):
    db = ExtDB(str(tmp_path / "goc.db"))
    monkeypatch.setattr(bootstrap, "get_db", lambda: db)
    accounts.create_user(db, username="that", password="matkhau-123", role="admin", full_name="Thật")
    blocked = tmp_path / "la-file"
    blocked.write_text("x")
    monkeypatch.setenv("EXT_BACKUP_DIR", str(blocked))
    bootstrap.backup_databases()
    assert "Không sao lưu được" in caplog.text
    db.close()
