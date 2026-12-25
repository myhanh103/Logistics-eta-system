from datetime import datetime, timedelta, timezone

from delivery_flow import API, confirmed, make_route


def stamp(moment):
    return moment.isoformat(timespec="seconds")


def send(client, h, rid, lat, lng, moment, who="ship1"):
    return client.post(f"{API}/routes/{rid}/gps", headers=h[who], json={"lat": lat, "lng": lng, "timestamp": stamp(moment)})


def finished_route(client, world, db):
    order = confirmed(client, world, lat=10.7900, lng=106.7020)
    rid = make_route(client, world, [order])["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    now = datetime.now(timezone.utc)
    db.execute("UPDATE routes SET started_at = ? WHERE route_id = ?", (stamp(now - timedelta(minutes=20)), rid))
    assert send(client, world, rid, 10.7780, 106.7010, now - timedelta(minutes=15)).status_code == 200
    assert client.post(f"{API}/routes/{rid}/orders/{order['order_id']}/deliver", headers=world["ship1"]).status_code == 200
    return rid, order, now


def test_points_measured_before_the_end_are_kept(client, world, db):
    rid, order, now = finished_route(client, world, db)
    before = db.one("SELECT COUNT(*) AS n FROM eta_logs")["n"]
    for minutes, lat in ((10, 10.7840), (5, 10.7900)):
        r = send(client, world, rid, lat, 106.7020, now - timedelta(minutes=minutes))
        assert r.status_code == 200 and r.json()["late"] is True, r.text
    assert db.one("SELECT COUNT(*) AS n FROM gps_locations WHERE route_id = ?", (rid,))["n"] == 3
    assert db.one("SELECT COUNT(*) AS n FROM eta_logs")["n"] == before
    arrived = db.one("SELECT arrived_at FROM route_stops WHERE route_id = ?", (rid,))["arrived_at"]
    assert arrived == stamp(now - timedelta(minutes=5))
    assert client.get(f"{API}/routes/{rid}", headers=world["ship1"]).json()["status"] == "COMPLETED"


def test_resending_a_late_point_stores_it_once(client, world, db):
    rid, _, now = finished_route(client, world, db)
    for _ in range(2):
        assert send(client, world, rid, 10.7840, 106.7020, now - timedelta(minutes=10)).status_code == 200
    assert db.one("SELECT COUNT(*) AS n FROM gps_locations WHERE route_id = ?", (rid,))["n"] == 2


def test_points_outside_the_trip_are_refused(client, world, db):
    rid, _, now = finished_route(client, world, db)
    db.execute("UPDATE routes SET completed_at = ? WHERE route_id = ?", (stamp(now - timedelta(minutes=2)), rid))
    assert send(client, world, rid, 10.7840, 106.7020, now).status_code == 409
    assert send(client, world, rid, 10.7840, 106.7020, now - timedelta(hours=2)).status_code == 409
    assert send(client, world, rid, 10.7840, 106.7020, now - timedelta(minutes=10), "ship2").status_code == 403
