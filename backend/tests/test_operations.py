import threading
import time

import pytest

from logistics.features.tracking import eta_gateway as legacy
from logistics.core import single_worker
from delivery_flow import API, DEPOT, _REOPT_T, confirmed, iso, make_route

SLOW_S = 1.0
READ_BOUND_S = 0.5


@pytest.mark.parametrize("environ,argv,n", [
    ({}, ["uvicorn", "logistics.main:app", "--reload"], 1),
    ({"WEB_CONCURRENCY": "3"}, ["uvicorn", "logistics.main:app"], 3),
    ({}, ["uvicorn", "logistics.main:app", "--workers", "2"], 2),
    ({}, ["uvicorn", "logistics.main:app", "--workers=4"], 4),
    ({}, ["gunicorn", "-w", "2", "-k", "uvicorn.workers.UvicornWorker", "logistics.main:app"], 2),
    ({}, ["gunicorn", "-w3", "logistics.main:app"], 3),
])
def test_requested_workers(environ, argv, n):
    assert single_worker.requested_workers(environ, argv) == n


def test_refuses_more_than_one_worker():
    with pytest.raises(RuntimeError, match="1 tiến trình"):
        single_worker.ensure_single_worker(":memory:", {"WEB_CONCURRENCY": "2"}, ["uvicorn"])
    assert single_worker.ensure_single_worker(":memory:", {}, ["uvicorn", "--reload"]) is None


def test_second_process_on_same_db_fails_fast(tmp_path):
    db_path = str(tmp_path / "ext.db")
    first = single_worker.acquire_lock(db_path)
    try:
        t0 = time.monotonic()
        with pytest.raises(RuntimeError, match="tiến trình khác"):
            single_worker.acquire_lock(db_path, wait_s=0.2)
        assert time.monotonic() - t0 < 1.0
    finally:
        single_worker.release_lock(first)
    again = single_worker.acquire_lock(db_path)
    single_worker.release_lock(again)


def test_lock_retries_until_previous_holder_releases(tmp_path):
    db_path = str(tmp_path / "ext.db")
    holder = single_worker.acquire_lock(db_path)
    threading.Timer(0.3, single_worker.release_lock, args=(holder,)).start()
    t0 = time.monotonic()
    lock = single_worker.acquire_lock(db_path)
    elapsed = time.monotonic() - t0
    single_worker.release_lock(lock)
    assert 0.2 <= elapsed < single_worker.LOCK_WAIT_S


def _timed_read_while(client, world, started, worker):
    t = threading.Thread(target=worker)
    t.start()
    assert started.wait(5), "OSRM giả không được gọi"
    t0 = time.monotonic()
    r = client.get(f"{API}/orders", headers=world["nv1"])
    elapsed = time.monotonic() - t0
    t.join()
    assert r.status_code == 200
    return elapsed


def test_create_route_does_not_hold_db_lock_while_osrm_is_slow(client, world, monkeypatch):
    from logistics.features.tracking import trip_replay_service
    started = threading.Event()

    def slow_osrm(points):
        started.set()
        time.sleep(SLOW_S)
        return {"success": False, "error": "OSRM giả chậm"}
    monkeypatch.setattr(trip_replay_service, "get_route_with_error_handling", slow_osrm)
    a, b = confirmed(client, world), confirmed(client, world, user="kh2", lat=10.79, lng=106.70)
    out = {}

    def create():
        out["r"] = client.post(f"{API}/routes", headers=world["nv1"], json={
            "shipper_id": client.get(f"{API}/shippers", headers=world["nv1"]).json()[0]["shipper_id"],
            "order_ids": [a["order_id"], b["order_id"]], "depot": DEPOT, "optimize": False})
    assert _timed_read_while(client, world, started, create) < READ_BOUND_S
    assert out["r"].status_code == 201, out["r"].text
    assert out["r"].json()["status"] == "PLANNED"


def test_create_route_rechecks_orders_after_osrm(client, world, db, monkeypatch):
    from logistics.features.tracking import trip_replay_service
    from logistics.features.tracking.trip_state_service import trip_state_service
    a = confirmed(client, world)

    def osrm_then_cancel(points):
        db.execute("UPDATE orders SET status = 'CANCELLED' WHERE order_id = ?", (a["order_id"],))
        return {"success": False, "error": "OSRM giả"}
    monkeypatch.setattr(trip_replay_service, "get_route_with_error_handling", osrm_then_cancel)
    n_trips = len(trip_state_service.list_trips())
    r = client.post(f"{API}/routes", headers=world["nv1"], json={
        "shipper_id": client.get(f"{API}/shippers", headers=world["nv1"]).json()[0]["shipper_id"],
        "order_ids": [a["order_id"]], "depot": DEPOT, "optimize": False})
    assert r.status_code == 409, r.text
    assert client.get(f"{API}/routes", headers=world["nv1"]).json() == []
    assert len(trip_state_service.list_trips()) == n_trips


def test_gps_reopt_does_not_hold_db_lock_while_osrm_is_slow(client, world, monkeypatch):
    from logistics.features.delivery_routes import reopt_service
    a = confirmed(client, world, lat=10.771, lng=106.701, deadline=iso(2000))
    b = confirmed(client, world, user="kh2", lat=10.772, lng=106.702, deadline=iso(950))
    c = confirmed(client, world, lat=10.773, lng=106.703, deadline=iso(10_000))
    rid = make_route(client, world, [a, b, c])["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    started = threading.Event()

    def slow_matrices(client_, origin, geo_stops):
        started.set()
        time.sleep(SLOW_S)
        return _REOPT_T, _REOPT_T
    monkeypatch.setattr(reopt_service, "matrices_from_osrm", slow_matrices)
    out = {}

    def ping():
        out["r"] = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"],
                               json={"lat": 10.7769, "lng": 106.7009, "timestamp": iso(-5)})
    assert _timed_read_while(client, world, started, ping) < READ_BOUND_S
    assert out["r"].status_code == 200, out["r"].text
    assert client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json()


@pytest.mark.parametrize("action", ["cancel", "reorder"])
def test_reopt_result_dropped_when_route_changes_during_slow_osrm(client, world, db, monkeypatch, action):
    from logistics.features.delivery_routes import reopt_service, routes_service
    a = confirmed(client, world, lat=10.771, lng=106.701, deadline=iso(2000))
    b = confirmed(client, world, user="kh2", lat=10.772, lng=106.702, deadline=iso(950))
    c = confirmed(client, world, lat=10.773, lng=106.703, deadline=iso(10_000))
    rid = make_route(client, world, [a, b, c])["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    staff_id = db.one("SELECT user_id FROM users WHERE username = 'nv1'")["user_id"]

    def matrices_then_change(client_, origin, geo_stops):
        if action == "cancel":
            routes_service.cancel_route(db, {"user_id": staff_id}, rid, "Xe hỏng")
        else:
            with db.tx():
                routes_service.apply_stop_sequence(db, rid, [a["order_code"], c["order_code"], b["order_code"]])
        return _REOPT_T, _REOPT_T
    monkeypatch.setattr(reopt_service, "matrices_from_osrm", matrices_then_change)
    n_notes = db.one("SELECT COUNT(*) AS n FROM notifications WHERE type = 'REOPT_SUGGESTED'")["n"]
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"],
                    json={"lat": 10.7769, "lng": 106.7009, "timestamp": iso(-5)})
    assert r.status_code == 200, r.text
    assert db.one("SELECT last_reopt_at FROM routes WHERE route_id = ?", (rid,))["last_reopt_at"] is None
    assert db.all("SELECT 1 FROM reopt_suggestions WHERE route_id = ?", (rid,)) == []
    assert db.one("SELECT COUNT(*) AS n FROM notifications WHERE type = 'REOPT_SUGGESTED'")["n"] == n_notes


def _started_route(client, world):
    a = confirmed(client, world, lat=10.771, lng=106.701)
    b = confirmed(client, world, user="kh2", lat=10.772, lng=106.702)
    rid = make_route(client, world, [a, b])["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    return rid, a


@pytest.mark.parametrize("action", ["deliver", "fail"])
def test_deliver_waiting_for_slow_gps_ingest_does_not_block_db(client, world, monkeypatch, action):
    from logistics.features.tracking import telemetry_api as endpoints
    rid, a = _started_route(client, world)
    started = threading.Event()
    real_eta = endpoints.calculate_realtime_eta_and_risk

    def slow_eta(**kw):
        started.set()
        time.sleep(SLOW_S)
        return real_eta(**kw)
    monkeypatch.setattr(endpoints, "calculate_realtime_eta_and_risk", slow_eta)
    out = {}

    def ping():
        out["gps"] = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"],
                                 json={"lat": 10.80, "lng": 106.66, "timestamp": iso(-5)})

    def act():
        body = {} if action == "deliver" else {"reason": "khách vắng"}
        out["act"] = client.post(f"{API}/routes/{rid}/orders/{a['order_id']}/{action}", headers=world["ship1"], json=body)

    gps = threading.Thread(target=ping)
    gps.start()
    assert started.wait(5), "OSRM giả không được gọi"
    elapsed = _timed_read_while_waiting(client, world, act)
    gps.join()
    assert elapsed < READ_BOUND_S
    assert out["gps"].status_code == 200, out["gps"].text
    assert out["act"].status_code == 200, out["act"].text
    expected = "COMPLETED" if action == "deliver" else "FAILED"
    route = out["act"].json()
    assert next(s for s in route["stops"] if s["order_id"] == a["order_id"])["status"] == expected
    trip = legacy.get_trip(route["trip_id"])
    assert next(s for s in trip["stops"] if s["order_id"] == a["order_code"])["status"] == expected


def _timed_read_while_waiting(client, world, worker, settle_s=0.2):
    t = threading.Thread(target=worker)
    t.start()
    time.sleep(settle_s)
    t0 = time.monotonic()
    r = client.get(f"{API}/orders", headers=world["nv1"])
    elapsed = time.monotonic() - t0
    t.join()
    assert r.status_code == 200
    return elapsed


def test_deliver_commits_even_if_legacy_trip_write_fails(client, world, db, monkeypatch):
    rid, a = _started_route(client, world)

    def broken(*args, **kw):
        raise RuntimeError("store chuyến cũ lỗi")
    monkeypatch.setattr(legacy, "sync_trip_stops", broken)
    r = client.post(f"{API}/routes/{rid}/orders/{a['order_id']}/deliver", headers=world["ship1"])
    assert r.status_code == 200, r.text
    assert db.one("SELECT status FROM orders WHERE order_id = ?", (a["order_id"],))["status"] == "DELIVERED"


def test_legacy_trip_writes_are_not_called_inside_db_tx(client, world, db, monkeypatch):
    from logistics.features.tracking.trip_state_service import trip_state_service
    real_lock = trip_state_service.trip_lock
    inside = []

    def spy(trip_id):
        inside.append(db._pending_after_commit is not None)
        return real_lock(trip_id)
    monkeypatch.setattr(trip_state_service, "trip_lock", spy)
    rid, a = _started_route(client, world)
    c = confirmed(client, world, lat=10.773, lng=106.703)
    inside.clear()
    assert client.post(f"{API}/routes/{rid}/orders", headers=world["nv1"],
                       json={"order_id": c["order_id"]}).status_code in (200, 201)
    assert client.post(f"{API}/routes/{rid}/orders/{a['order_id']}/deliver", headers=world["ship1"]).status_code == 200
    assert inside and not any(inside)


def test_monitor_query_count_does_not_grow_with_routes(client, world, db):
    from logistics.features.delivery_routes import routes_service
    a = confirmed(client, world, lat=10.8200, lng=106.7400)
    b = confirmed(client, world, user="kh2", lat=10.79, lng=106.70)
    rid = make_route(client, world, [a, b])["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009, "timestamp": iso(-5)})
    before = client.get(f"{API}/monitor", headers=world["nv1"]).json()

    r0 = db.one("SELECT * FROM routes WHERE route_id = ?", (rid,))
    plan = {"geometry": {"type": "LineString", "coordinates": [[106.7009, 10.7769], [106.74, 10.82]]},
            "distance_km": 1.0, "osrm_duration_min": None, "source": "FALLBACK_STRAIGHT_LINE"}
    for i in range(49):
        trip_id = f"RT-T16-{i}"
        legacy.create_trip(trip_id, "TRUCK_A", DEPOT, [{"order_id": a["order_code"], "lat": a["lat"], "lng": a["lng"]}],
                           plan=plan)
        new = db.execute("INSERT INTO routes(shipper_id, trip_id, depot_lat, depot_lng, status, created_at) "
                         "VALUES (?,?,?,?,'IN_PROGRESS',?)", (r0["shipper_id"], trip_id, DEPOT["lat"], DEPOT["lng"],
                                                             r0["created_at"])).lastrowid
        db.execute("INSERT INTO route_stops(route_id, order_id, seq) VALUES (?,?,1)", (new, a["order_id"]))
        db.execute("INSERT INTO gps_locations(route_id, shipper_id, lat, lng, recorded_at, created_at) "
                   "VALUES (?,?,10.777,106.701,?,?)", (new, r0["shipper_id"], iso(-3), iso(-3)))
        db.execute("INSERT INTO delay_alerts(route_id, order_id, level, eta_min, slack_min, created_at) "
                   "VALUES (?,?,'late',30,-5,?)", (new, a["order_id"], iso(-3)))

    statements, me = [], threading.get_ident()
    db._conn.set_trace_callback(lambda q: statements.append(q) if threading.get_ident() == me else None)
    try:
        m = routes_service.monitor(db)
    finally:
        db._conn.set_trace_callback(None)
    assert len(m) == 50
    assert len(statements) <= 6, statements

    still = lambda r: {k: v for k, v in r.items() if k != "gps_silent_min"}  # noqa: E731
    assert still(m[-1]) == still(before[0])
    assert set(m[0]) == set(before[0]) and set(m[0]["live"]) == set(before[0]["live"])
    assert set(m[0]["stops"][0]) == set(before[0]["stops"][0])
    assert m[0]["live"]["trail"][0]["lat"] == 10.777 and m[0]["open_alerts"][0]["level"] == "late"
    assert set(m[0]["open_alerts"][0]) == {"alert_id", "order_id", "level", "eta_min", "slack_min", "created_at"}
    assert still(m[0]) == still(client.get(f"{API}/monitor", headers=world["nv1"]).json()[0])


def test_monitor_trail_keeps_last_points_oldest_first(client, world, db):
    from logistics.features.delivery_routes import routes_service
    a = confirmed(client, world, lat=10.8200, lng=106.7400)
    rid = make_route(client, world, [a])["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009, "timestamp": iso(-60)})
    sid = db.one("SELECT shipper_id FROM routes WHERE route_id = ?", (rid,))["shipper_id"]
    for i in range(routes_service._TRAIL_LIMIT + 5):
        db.execute("INSERT INTO gps_locations(route_id, shipper_id, lat, lng, recorded_at, created_at) VALUES (?,?,?,?,?,?)",
                   (rid, sid, 10.70 + i / 1000, 106.7, iso(-50 + i), iso(-50 + i)))
    trail = routes_service.monitor(db)[0]["live"]["trail"]
    assert len(trail) == routes_service._TRAIL_LIMIT
    assert trail[-1]["lat"] == pytest.approx(10.70 + (routes_service._TRAIL_LIMIT + 4) / 1000)
    assert [p["lat"] for p in trail] == sorted(p["lat"] for p in trail)


def test_ext_osrm_client_uses_shared_policy(monkeypatch):
    from logistics.features.routing import osrm_config
    monkeypatch.delenv("OSRM_TIMEOUT_S", raising=False)
    monkeypatch.delenv("OSRM_MAX_ATTEMPTS", raising=False)
    c = legacy.osrm_client()
    assert c.config.timeout_s == osrm_config.DEFAULT_TIMEOUT_S
    assert c.config.max_attempts == osrm_config.DEFAULT_MAX_ATTEMPTS
    assert c._open is osrm_config.osrm_urlopen
