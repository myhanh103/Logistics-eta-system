import threading
import time

import pytest

from conftest import free_shipper, give_vehicle
from logistics.features.tracking import eta_gateway as legacy
from logistics.core.db import get_db
from logistics.core.errors import ExtError
from delivery_flow import API, DEPOT, confirmed, iso, make_route, notes, shipper_id

A, B, C, D = (10.7790, 106.7020), (10.7830, 106.7050), (10.7870, 106.7080), (10.7910, 106.7110)


def _status(client, world, oid):
    return client.get(f"{API}/orders/{oid}", headers=world["nv1"]).json()["status"]


def _gps(client, world, rid, pt, ts):
    return client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"],
                       json={"lat": pt[0], "lng": pt[1], "speed_kmh": 20, "timestamp": ts})


def _cancel(client, world, rid, who="nv1", reason="Xe hỏng, chuyển đơn cho shipper khác"):
    return client.post(f"{API}/routes/{rid}/cancel", headers=world[who], json={"reason": reason})


def _shipper_status(client, world, sid):
    rows = client.get(f"{API}/shippers?include_locked=true", headers=world["nv1"]).json()
    return next(s["status"] for s in rows if s["shipper_id"] == sid)


def _audit(client, world, rid):
    return client.get(f"{API}/audit-log?entity_type=route&entity_id={rid}", headers=world["admin"]).json()


def test_cancel_running_route_releases_open_stops_and_keeps_outcomes(client, world):
    a, b = confirmed(client, world, lat=A[0], lng=A[1]), confirmed(client, world, user="kh2", lat=B[0], lng=B[1])
    c, d = confirmed(client, world, lat=C[0], lng=C[1]), confirmed(client, world, user="kh2", lat=D[0], lng=D[1])
    route = make_route(client, world, [a, b, c, d])
    rid, sid = route["route_id"], route["shipper_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    assert _gps(client, world, rid, A, iso(-90)).status_code == 200
    assert client.post(f"{API}/routes/{rid}/orders/{a['order_id']}/deliver", headers=world["ship1"]).status_code == 200
    assert client.post(f"{API}/routes/{rid}/orders/{b['order_id']}/fail", headers=world["ship1"],
                       json={"reason": "khách vắng"}).status_code == 200
    j = _gps(client, world, rid, C, iso(-30)).json()
    assert j["arrived_stops"] == [c["order_code"]]

    assert _cancel(client, world, rid, who="ship1").status_code == 403
    assert _cancel(client, world, rid, who="kh1").status_code == 403
    assert client.post(f"{API}/routes/{rid}/cancel", headers=world["nv1"], json={}).status_code == 422
    r = _cancel(client, world, rid)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "CANCELLED"
    assert [s["status"] for s in body["stops"]] == ["COMPLETED", "FAILED", "CANCELLED", "CANCELLED"]
    assert [_status(client, world, o["order_id"]) for o in (a, b, c, d)] == ["DELIVERED", "FAILED", "CONFIRMED", "CONFIRMED"]
    assert _shipper_status(client, world, sid) == "AVAILABLE"
    assert any(n["title"] == "Đơn hàng sẽ được giao lại" for n in notes(client, world, "kh1"))

    assert _gps(client, world, rid, D, iso(30)).status_code == 409
    trip = legacy.get_trip(body["trip_id"])
    assert trip["status"] == "CANCELLED" and trip["eta_stale"] and "stop_etas" not in trip
    with pytest.raises(ExtError) as exc:
        legacy.ingest_gps(trip_id=body["trip_id"], device_id="X", lat=D[0], lng=D[1], speed_kmh=10, timestamp=iso(-1))
    assert exc.value.status == 409

    log = _audit(client, world, rid)
    assert any(e["action"] == "ROUTE_CANCELLED" and "Xe hỏng" in e["detail"] for e in log)
    assert _cancel(client, world, rid).status_code == 409

    other = make_route(client, world, [c, d], shipper=1)
    assert other["status"] == "PLANNED"


def test_cancel_planned_route(client, world):
    a = confirmed(client, world)
    route = make_route(client, world, [a])
    assert _status(client, world, a["order_id"]) == "ASSIGNED"
    r = _cancel(client, world, route["route_id"])
    assert r.status_code == 200, r.text
    assert _status(client, world, a["order_id"]) == "CONFIRMED"
    assert _shipper_status(client, world, route["shipper_id"]) == "AVAILABLE"
    assert _cancel(client, world, 9999).status_code == 404


def test_cancel_completed_route_409_and_outcome_unchanged(client, world):
    a = confirmed(client, world, lat=A[0], lng=A[1])
    rid = make_route(client, world, [a])["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    assert client.post(f"{API}/routes/{rid}/orders/{a['order_id']}/deliver", headers=world["ship1"]).status_code == 200
    assert client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["status"] == "COMPLETED"
    assert _cancel(client, world, rid).status_code == 409
    assert client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["status"] == "COMPLETED"
    assert _status(client, world, a["order_id"]) == "DELIVERED"


def test_lock_busy_shipper_cancels_route(client, world):
    a = confirmed(client, world, lat=A[0], lng=A[1])
    route = make_route(client, world, [a])
    rid, sid, sid2 = route["route_id"], route["shipper_id"], shipper_id(client, world, 1)
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    assert client.post(f"{API}/shippers/{sid}/lock", headers=world["nv1"]).status_code == 200
    assert client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["status"] == "CANCELLED"
    assert _status(client, world, a["order_id"]) == "CONFIRMED"
    assert _shipper_status(client, world, sid) == "AVAILABLE"
    assert any(e["action"] == "ROUTE_CANCELLED" and "khóa" in e["detail"] for e in _audit(client, world, rid))
    r = client.post(f"{API}/routes", headers=world["nv1"],
                    json={"shipper_id": sid2, "order_ids": [a["order_id"]], "depot": DEPOT, "optimize": False})
    assert r.status_code == 201, r.text


def test_breakdown_then_cancel_and_reroute(client, world):
    sid = shipper_id(client, world, 0)
    veh = give_vehicle(client, world, sid, "59X1-1", capacity_kg=500)
    a, b = confirmed(client, world, lat=A[0], lng=A[1]), confirmed(client, world, user="kh2", lat=B[0], lng=B[1])
    rid = make_route(client, world, [a, b])["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    r = client.post(f"{API}/routes/{rid}/exceptions", headers=world["ship1"], json={"category": "VEHICLE_BREAKDOWN"})
    assert r.status_code == 201, r.text
    exc_id = r.json()["exception_id"]
    assert client.get(f"{API}/vehicles/{veh['vehicle_id']}", headers=world["nv1"]).json()["status"] == "MAINTENANCE"

    assert _cancel(client, world, rid).status_code == 200
    assert make_route(client, world, [b], shipper=1)["status"] == "PLANNED"
    c = confirmed(client, world)
    blocked = client.post(f"{API}/routes", headers=world["nv1"], json={
        "shipper_id": sid, "order_ids": [a["order_id"], c["order_id"]], "depot": DEPOT, "optimize": False})
    assert blocked.status_code == 409 and "bảo trì" in blocked.json()["detail"]

    assert client.post(f"{API}/exceptions/{exc_id}/resolve", headers=world["nv1"]).status_code == 200
    assert client.get(f"{API}/vehicles/{veh['vehicle_id']}", headers=world["nv1"]).json()["status"] == "ACTIVE"
    assert make_route(client, world, [a, c])["status"] == "PLANNED"


def test_concurrent_create_route_same_shipper_only_one_wins(client, world, monkeypatch):
    real = legacy.optimize_sequence

    def slow(depot, orders):
        time.sleep(0.5)
        return real(depot, orders)
    monkeypatch.setattr(legacy, "optimize_sequence", slow)
    groups = ([confirmed(client, world, lat=10.7790, lng=106.7020),
               confirmed(client, world, user="kh2", lat=10.7795, lng=106.7025)],
              [confirmed(client, world, lat=10.7800, lng=106.7030),
               confirmed(client, world, user="kh2", lat=10.7805, lng=106.7035)])
    sid = shipper_id(client, world, 0)
    out = {}

    def go(k, orders):
        out[k] = client.post(f"{API}/routes", headers=world["nv1"], json={
            "shipper_id": sid, "order_ids": [o["order_id"] for o in orders], "depot": DEPOT, "optimize": True}).status_code
    ts = [threading.Thread(target=go, args=(i, g)) for i, g in enumerate(groups)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sorted(out.values()) == [201, 409]
    routes = client.get(f"{API}/routes", headers=world["nv1"]).json()
    assert len([r for r in routes if r["shipper_id"] == sid and r["status"] == "PLANNED"]) == 1
    loser = groups[0] if out[0] == 409 else groups[1]
    assert all(_status(client, world, o["order_id"]) == "CONFIRMED" for o in loser)


def _route_body(client, world, orders, shipper=0):
    return {"shipper_id": shipper_id(client, world, shipper), "order_ids": [o["order_id"] for o in orders],
            "depot": DEPOT, "optimize": False}


def test_route_needs_active_vehicle(client, world):
    a = confirmed(client, world)
    sid = shipper_id(client, world, 0)
    free_shipper(client, world, sid)
    r = client.post(f"{API}/routes", headers=world["nv1"], json=_route_body(client, world, [a]))
    assert r.status_code == 409 and "chưa được gán xe" in r.json()["detail"]
    veh = give_vehicle(client, world, sid, "XE-MOI")
    for status, word in (("MAINTENANCE", "bảo trì"), ("INACTIVE", "ngừng hoạt động")):
        client.put(f"{API}/vehicles/{veh['vehicle_id']}", headers=world["nv1"], json={"status": status})
        r = client.post(f"{API}/routes", headers=world["nv1"], json=_route_body(client, world, [a]))
        assert r.status_code == 409 and word in r.json()["detail"], r.text
    assert _status(client, world, a["order_id"]) == "CONFIRMED"


def test_shipper_list_shows_fleet_vehicle(client, world):
    sid = shipper_id(client, world, 0)
    row = next(s for s in client.get(f"{API}/shippers", headers=world["nv1"]).json() if s["shipper_id"] == sid)
    assert row["fleet_vehicle_status"] == "ACTIVE" and row["fleet_plate"]
    free_shipper(client, world, sid)
    row = next(s for s in client.get(f"{API}/shippers", headers=world["nv1"]).json() if s["shipper_id"] == sid)
    assert row["fleet_vehicle_status"] is None and row["fleet_plate"] is None


def test_missing_weight_counts_zero_with_warning(client, world):
    o = client.post(f"{API}/orders", headers=world["kh1"], json={
        "items": [{"item_name": "Thư", "quantity": 1}], "delivery_address": "Q1", "lat": 10.78, "lng": 106.70}).json()
    assert client.post(f"{API}/orders/{o['order_id']}/confirm", headers=world["nv1"]).status_code == 200
    heavy = confirmed(client, world, user="kh2")
    r = client.post(f"{API}/routes", headers=world["nv1"], json=_route_body(client, world, [o, heavy]))
    assert r.status_code == 201, r.text
    warnings = r.json()["warnings"]
    assert len(warnings) == 1 and o["order_code"] in warnings[0] and "0 kg" in warnings[0]
    ok = make_route(client, world, [confirmed(client, world)], shipper=1)
    assert ok["warnings"] == []


def test_duplicate_open_exception_blocked_until_resolved(client, world):
    a = confirmed(client, world)
    rid = make_route(client, world, [a])["route_id"]
    url = f"{API}/routes/{rid}/exceptions"
    first = client.post(url, headers=world["ship1"], json={"category": "GPS_LOST"})
    assert first.status_code == 201
    dup = client.post(url, headers=world["ship1"], json={"category": "GPS_LOST", "note": "vẫn mất"})
    assert dup.status_code == 409 and "đang mở" in dup.json()["detail"]
    assert client.post(url, headers=world["ship1"], json={"category": "OTHER"}).status_code == 201
    assert client.post(f"{API}/exceptions/{first.json()['exception_id']}/resolve", headers=world["nv1"]).status_code == 200
    assert client.post(url, headers=world["ship1"], json={"category": "GPS_LOST"}).status_code == 201


def test_duplicate_exception_keyed_by_order_and_other_never_deduped(client, world):
    a, b = confirmed(client, world), confirmed(client, world, user="kh2", lat=B[0], lng=B[1])
    rid = make_route(client, world, [a, b])["route_id"]
    url = f"{API}/routes/{rid}/exceptions"
    for cat in ("CUSTOMER_UNAVAILABLE", "WRONG_ADDRESS", "MISSED_WINDOW"):
        assert client.post(url, headers=world["ship1"], json={"category": cat, "order_id": a["order_id"]}).status_code == 201
        assert client.post(url, headers=world["ship1"], json={"category": cat, "order_id": b["order_id"]}).status_code == 201
        assert client.post(url, headers=world["ship1"], json={"category": cat, "order_id": a["order_id"]}).status_code == 409
    for _ in range(2):
        assert client.post(url, headers=world["ship1"], json={"category": "OTHER", "note": "x"}).status_code == 201


def test_old_schema_db_gets_new_columns(tmp_path):
    import sqlite3
    from logistics.core.db import ExtDB
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE exceptions (
          exception_id INTEGER PRIMARY KEY AUTOINCREMENT, route_id INTEGER NOT NULL, order_id INTEGER,
          category TEXT NOT NULL, note TEXT, status TEXT NOT NULL DEFAULT 'OPEN', created_by INTEGER,
          created_at TEXT NOT NULL, resolved_at TEXT, resolved_by INTEGER);
        INSERT INTO exceptions(route_id, category, created_at) VALUES (1, 'GPS_LOST', '2026-12-01T00:00:00');
    """)
    conn.commit()
    conn.close()
    for _ in range(2):
        db = ExtDB(path)
        cols = {r["name"] for r in db.all("PRAGMA table_info(exceptions)")}
        assert "maintenance_vehicle_id" in cols
        assert db.one("SELECT category, maintenance_vehicle_id FROM exceptions") == {
            "category": "GPS_LOST", "maintenance_vehicle_id": None}
        db.close()


def test_resolve_only_restores_vehicle_it_put_in_maintenance(client, world):
    sid = shipper_id(client, world, 0)
    veh = give_vehicle(client, world, sid, "XE-BT")
    a = confirmed(client, world)
    rid = make_route(client, world, [a])["route_id"]
    client.put(f"{API}/vehicles/{veh['vehicle_id']}", headers=world["nv1"], json={"status": "MAINTENANCE"})
    r = client.post(f"{API}/routes/{rid}/exceptions", headers=world["ship1"], json={"category": "VEHICLE_BREAKDOWN"})
    assert r.status_code == 201
    assert client.post(f"{API}/exceptions/{r.json()['exception_id']}/resolve", headers=world["nv1"]).status_code == 200
    assert client.get(f"{API}/vehicles/{veh['vehicle_id']}", headers=world["nv1"]).json()["status"] == "MAINTENANCE"
    assert get_db().one("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'VEHICLE_RESTORED'")["n"] == 0


def test_multi_vehicle_skips_shipper_without_active_vehicle(client, world):
    free_shipper(client, world, shipper_id(client, world, 1))
    orders = [confirmed(client, world, lat=DEPOT["lat"] + 0.01, lng=DEPOT["lng"]),
              confirmed(client, world, user="kh2", lat=DEPOT["lat"] - 0.01, lng=DEPOT["lng"])]
    r = client.post(f"{API}/routes/multi-vehicle", headers=world["nv1"],
                    json={"order_ids": [o["order_id"] for o in orders], "depot": DEPOT})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [rt["shipper_id"] for rt in body["created_routes"]] == [shipper_id(client, world, 0)]
    assert body["failed_groups"] == []
