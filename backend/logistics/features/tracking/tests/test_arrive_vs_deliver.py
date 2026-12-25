from logistics.features.tracking import eta_gateway as legacy
from logistics.core.db import get_db
from delivery_flow import API, confirmed, iso, make_route, notes


def _route(client, world, orders):
    rid = make_route(client, world, orders)["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    return rid


def _gps(client, world, rid, lat, lng, ts, speed=30):
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"],
                    json={"lat": lat, "lng": lng, "speed_kmh": speed, "timestamp": ts})
    assert r.status_code == 200, r.text
    return r.json()


def _deliver(client, world, rid, oid, who="ship1"):
    return client.post(f"{API}/routes/{rid}/orders/{oid}/deliver", headers=world[who])


def _stop_row(rid, oid):
    return get_db().one("SELECT * FROM route_stops WHERE route_id = ? AND order_id = ?", (rid, oid))


def _trip_stop(client, world, rid, code):
    trip_id = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["trip_id"]
    return next(s for s in legacy.get_trip(trip_id)["stops"] if s["order_id"] == code)


def test_drive_by_only_marks_arrived_no_delivered_no_customer_notice(client, world):
    a = confirmed(client, world, lat=10.7790, lng=106.7020)
    rid = _route(client, world, [a])
    ts = iso(-5)
    j = _gps(client, world, rid, 10.7800, 106.7020, ts, speed=40)
    assert j["completed_stops"] == [] and j["arrived_stops"] == [a["order_code"]]
    assert j["next_stop"] == a["order_code"]
    assert client.get(f"{API}/orders/{a['order_id']}", headers=world["kh1"]).json()["status"] == "IN_DELIVERY"
    assert "Giao hàng thành công" not in [n["title"] for n in notes(client, world, "kh1")]
    route = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()
    assert route["status"] == "IN_PROGRESS"
    assert route["stops"][0]["status"] == "PENDING" and route["stops"][0]["arrived_at"] == ts
    assert _trip_stop(client, world, rid, a["order_code"])["status"] == "ARRIVED"
    r = client.post(f"{API}/routes/{rid}/orders/{a['order_id']}/fail", headers=world["ship1"], json={"reason": "khách vắng"})
    assert r.status_code == 200, r.text
    assert client.get(f"{API}/orders/{a['order_id']}", headers=world["kh1"]).json()["status"] == "FAILED"
    failed = _trip_stop(client, world, rid, a["order_code"])
    assert failed["status"] == "FAILED" and failed["completed_at"]


def test_arrived_stop_is_current_stop_in_live_eta(client, world):
    a = confirmed(client, world, lat=10.7790, lng=106.7020)
    b = confirmed(client, world, user="kh2", lat=10.7830, lng=106.7050)
    rid = _route(client, world, [a, b])
    j = _gps(client, world, rid, 10.7790, 106.7020, iso(-30), speed=0)
    etas = j["route"]["live"]["stop_etas"]
    assert [s["order_id"] for s in etas] == [a["order_code"], b["order_code"]]
    assert etas[0]["eta_min"] <= 2.0


def test_shipper_confirms_delivery(client, world):
    a = confirmed(client, world, lat=10.7790, lng=106.7020)
    b = confirmed(client, world, user="kh2", lat=10.7830, lng=106.7050)
    rid = _route(client, world, [a, b])
    _gps(client, world, rid, 10.7791, 106.7020, iso(-60))
    assert _deliver(client, world, rid, a["order_id"], who="ship2").status_code == 403
    assert _deliver(client, world, rid, a["order_id"], who="nv1").status_code == 403
    r = _deliver(client, world, rid, a["order_id"])
    assert r.status_code == 200, r.text
    assert client.get(f"{API}/orders/{a['order_id']}", headers=world["kh1"]).json()["status"] == "DELIVERED"
    assert any(n["title"] == "Giao hàng thành công" for n in notes(client, world, "kh1"))
    row = _stop_row(rid, a["order_id"])
    assert row["status"] == "COMPLETED" and row["completed_at"] and row["delivered_distance_m"] < 50
    ts = _trip_stop(client, world, rid, a["order_code"])
    assert ts["status"] == "COMPLETED" and ts["completed_at"] and ts["arrived_at"]
    assert _deliver(client, world, rid, a["order_id"]).status_code == 409
    assert client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["status"] == "IN_PROGRESS"

    r = _deliver(client, world, rid, b["order_id"])
    assert r.status_code == 200, r.text
    row = _stop_row(rid, b["order_id"])
    assert row["status"] == "COMPLETED" and row["arrived_at"] is None and row["delivered_distance_m"] > 400
    progress = client.get(f"{API}/orders/{b['order_id']}", headers=world["nv1"]).json()["progress"]
    assert progress[-1]["status"] == "DELIVERED" and "chưa ghi nhận tới điểm" in progress[-1]["note"]
    route = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()
    assert route["status"] == "COMPLETED"
    assert client.get(f"{API}/shippers", headers=world["nv1"]).json()[0]["status"] == "AVAILABLE"
    assert client.get(f"/api/v1/trips/{route['trip_id']}/status", headers=world["nv1"]).json()["status"] == "COMPLETED"


def test_deliver_requires_started_route_and_known_stop(client, world):
    a = confirmed(client, world)
    rid = make_route(client, world, [a])["route_id"]
    assert _deliver(client, world, rid, a["order_id"]).status_code == 409
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    assert _deliver(client, world, rid, 999999).status_code == 409
    r = _deliver(client, world, rid, a["order_id"])
    assert r.status_code == 200 and _stop_row(rid, a["order_id"])["delivered_distance_m"] is None


def _recording_matrices(calls):
    import math

    def fake(client, origin, geo_stops):
        calls.append([g.order_id for g in geo_stops])
        pts = [origin] + [(g.lat, g.lon) for g in geo_stops]
        dist = [[math.hypot(a[0] - b[0], a[1] - b[1]) * 111_000 for b in pts] for a in pts]
        return [[v / 10.0 for v in row] for row in dist], dist
    return fake


def test_reopt_and_simulation_skip_arrived_stop_vehicle_has_left(client, world, monkeypatch):
    from logistics.features.simulation import simulation_service
    from logistics.features.delivery_routes import reopt_service, routes_service
    reopt_calls, sim_calls = [], []
    monkeypatch.setattr(reopt_service, "matrices_from_osrm", _recording_matrices(reopt_calls))
    monkeypatch.setattr(simulation_service, "matrices_from_osrm", _recording_matrices(sim_calls))
    a = confirmed(client, world, lat=10.7790, lng=106.7020, deadline=iso(100_000))
    b = confirmed(client, world, user="kh2", lat=10.7830, lng=106.7050, deadline=iso(100_000))
    c = confirmed(client, world, lat=10.7870, lng=106.7080, deadline=iso(100_000))
    rid = _route(client, world, [a, b, c])
    codes = lambda *os_: [o["order_code"] for o in os_]  # noqa: E731

    _gps(client, world, rid, 10.7790, 106.7020, iso(-120))
    assert reopt_calls[-1] == codes(a, b, c)
    sim = lambda: client.post(f"{API}/routes/{rid}/simulate", headers=world["ship1"],  # noqa: E731
                              json={"scenario": "vehicle_delay", "vehicle_delay_min": 0})
    assert sim().json()["baseline"]["sequence"] == codes(a, b, c)

    j = _gps(client, world, rid, 10.7810, 106.7035, iso(-60))
    assert j["next_stop"] == b["order_code"]
    assert reopt_calls[-1] == codes(b, c)
    assert sim().json()["baseline"]["sequence"] == codes(b, c)
    route = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()
    trip = legacy.get_trip(route["trip_id"])
    assert reopt_service._compute_off_route_m(route, trip) < 60
    assert client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json() == []

    db = get_db()
    with db.tx():
        routes_service.apply_stop_sequence(db, rid, codes(c, b))
    route = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()
    assert [s["order_code"] for s in sorted(route["stops"], key=lambda s: s["seq"])] == codes(a, c, b)
    assert [s["order_id"] for s in legacy.get_trip(route["trip_id"])["stops"]] == codes(a, c, b)
    assert _deliver(client, world, rid, a["order_id"]).status_code == 200


def test_order_added_to_running_route_is_in_delivery_and_can_be_delivered_or_failed(client, world):
    a = confirmed(client, world)
    rid = _route(client, world, [a])
    for o, action in ((confirmed(client, world, user="kh2"), "deliver"), (confirmed(client, world, user="kh2"), "fail")):
        r = client.post(f"{API}/routes/{rid}/orders", headers=world["nv1"], json={"order_id": o["order_id"]})
        assert r.status_code == 201, r.text
        assert client.get(f"{API}/orders/{o['order_id']}", headers=world["kh2"]).json()["status"] == "IN_DELIVERY"
        body = {} if action == "deliver" else {"reason": "khách vắng"}
        r = client.post(f"{API}/routes/{rid}/orders/{o['order_id']}/{action}", headers=world["ship1"], json=body)
        assert r.status_code == 200, r.text
        expected = "DELIVERED" if action == "deliver" else "FAILED"
        assert client.get(f"{API}/orders/{o['order_id']}", headers=world["kh2"]).json()["status"] == expected
