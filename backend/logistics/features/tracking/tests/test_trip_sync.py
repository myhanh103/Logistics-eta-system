from logistics.features.tracking import eta_gateway as legacy
from delivery_flow import API, confirmed, make_route


def _collect_callbacks(monkeypatch, db):
    queue = []
    monkeypatch.setattr(db, "after_commit", queue.append)
    return queue


def _drain(queue):
    out = list(queue)
    queue.clear()
    return out


def _assert_trip_matches_route(db, rid):
    route = db.one("SELECT trip_id FROM routes WHERE route_id = ?", (rid,))
    stops = db.all("SELECT rs.status, rs.completed_at, o.order_code FROM route_stops rs JOIN orders o "
                   "ON o.order_id = rs.order_id WHERE rs.route_id = ? ORDER BY rs.seq", (rid,))
    trip = legacy.get_trip(route["trip_id"])
    by_code = {s["order_id"]: s for s in trip["stops"]}
    for s in stops:
        t = by_code.get(s["order_code"])
        if s["status"] == "PENDING":
            assert t and t["status"] in ("PENDING", "ARRIVED"), (s, t)
        else:
            assert t and t["status"] == s["status"], (s, t)
            if s["status"] != "CANCELLED":
                assert t["completed_at"] == s["completed_at"]
    open_codes = [s["order_id"] for s in trip["stops"] if s["status"] in ("PENDING", "ARRIVED")]
    assert open_codes == [s["order_code"] for s in stops if s["status"] == "PENDING"]
    return trip


def _started(client, world, n=2):
    orders = [confirmed(client, world, lat=10.771 + 0.001 * i, lng=106.701) for i in range(n)]
    rid = make_route(client, world, orders)["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    return rid, orders


def test_deliver_sync_running_before_add_sync_still_completes_new_stop(client, world, db, monkeypatch):
    rid, _ = _started(client, world)
    c = confirmed(client, world, lat=10.775, lng=106.705)
    queue = _collect_callbacks(monkeypatch, db)
    assert client.post(f"{API}/routes/{rid}/orders", headers=world["nv1"], json={"order_id": c["order_id"]}).status_code in (200, 201)
    add_cbs = _drain(queue)
    assert client.post(f"{API}/routes/{rid}/orders/{c['order_id']}/deliver", headers=world["ship1"]).status_code == 200
    deliver_cbs = _drain(queue)
    for cb in deliver_cbs + add_cbs:
        cb()
    trip = _assert_trip_matches_route(db, rid)
    assert next(s for s in trip["stops"] if s["order_id"] == c["order_code"])["status"] == "COMPLETED"


def test_older_reorder_running_last_does_not_win(client, world, db, monkeypatch):
    from logistics.features.delivery_routes.routes_service import apply_stop_sequence
    rid, orders = _started(client, world, n=3)
    a, b, c = (o["order_code"] for o in orders)
    queue = _collect_callbacks(monkeypatch, db)
    with db.tx():
        apply_stop_sequence(db, rid, [c, b, a])
    older = _drain(queue)
    with db.tx():
        apply_stop_sequence(db, rid, [b, a, c])
    newer = _drain(queue)
    for cb in newer + older:
        cb()
    trip = _assert_trip_matches_route(db, rid)
    assert [s["order_id"] for s in trip["stops"]] == [b, a, c]


def test_sync_keeps_live_arrived_state_and_is_idempotent(client, world, db):
    from logistics.features.delivery_routes.routes_service import sync_trip_from_route
    rid, orders = _started(client, world)
    trip_id = db.one("SELECT trip_id FROM routes WHERE route_id = ?", (rid,))["trip_id"]
    from logistics.features.tracking.trip_state_service import trip_state_service
    trip = legacy.get_trip(trip_id)
    trip["stops"][0].update(status="ARRIVED", arrived_at="2026-12-01T08:00:00+00:00")
    trip["stop_etas"], trip["eta_stale"] = [{"order_id": "x"}], False
    trip_state_service.save(trip)
    sync_trip_from_route(db, rid)
    after = legacy.get_trip(trip_id)
    assert after["stops"][0]["status"] == "ARRIVED" and after["stops"][0]["arrived_at"] == "2026-12-01T08:00:00+00:00"
    assert after["stop_etas"] and after["eta_stale"] is False
    assert client.post(f"{API}/routes/{rid}/orders/{orders[0]['order_id']}/deliver", headers=world["ship1"]).status_code == 200
    after = _assert_trip_matches_route(db, rid)
    assert after["stops"][0]["arrived_at"] == "2026-12-01T08:00:00+00:00" and after["eta_stale"] is True


def test_cancel_route_sync_cancels_trip(client, world, db):
    rid, _ = _started(client, world)
    assert client.post(f"{API}/routes/{rid}/cancel", headers=world["nv1"], json={"reason": "Xe hỏng"}).status_code == 200
    trip = _assert_trip_matches_route(db, rid)
    assert trip["status"] == "CANCELLED"
