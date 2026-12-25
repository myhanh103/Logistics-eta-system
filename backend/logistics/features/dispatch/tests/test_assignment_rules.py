from datetime import datetime, timedelta, timezone

import pytest

from instant_orders import API, PICK, ids, online, place

from logistics.core.db import now_iso
from logistics.features.dispatch import instant_service


def minutes_ago(minutes):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


def vehicle(client, h, who, kg):
    sid = ids(client, h)[who]
    for v in client.get(f"{API}/vehicles", headers=h["nv1"]).json():
        if v["assigned_shipper_id"] == sid:
            client.put(f"{API}/vehicles/{v['vehicle_id']}", headers=h["nv1"], json={"capacity_kg": kg})


def rest(client, h, who):
    assert client.post(f"{API}/shippers/me/accepting", headers=h[who], json={"accepting": False}).status_code == 200


def holder(client, h, order):
    return client.get(f"{API}/orders/{order['order_id']}", headers=h["nv1"]).json()


def cancel_route(client, h, order):
    r = client.post(f"{API}/routes/{order['route']['route_id']}/cancel", headers=h["nv1"], json={"reason": "đổi kế hoạch"})
    assert r.status_code == 200, r.text


def test_manager_can_give_a_cancelled_order_back_to_the_only_shipper(client, world):
    rest(client, world, "ship2")
    online(client, world, "ship1", 0.001)
    order = holder(client, world, place(client, world))
    cancel_route(client, world, order)
    assert holder(client, world, order)["status"] == "CONFIRMED"
    r = client.post(f"{API}/orders/{order['order_id']}/dispatch", headers=world["nv1"])
    assert r.status_code == 200 and r.json()["status"] == "ASSIGNED"


def test_order_returns_by_itself_after_the_waiting_time(client, world, db):
    rest(client, world, "ship2")
    online(client, world, "ship1", 0.001)
    order = holder(client, world, place(client, world))
    cancel_route(client, world, order)
    online(client, world, "ship1", 0.001)
    assert holder(client, world, order)["status"] == "CONFIRMED"
    db.execute("UPDATE delivery_progress SET created_at = '2026-01-01T00:00:00+00:00' WHERE order_id = ?", (order["order_id"],))
    online(client, world, "ship1", 0.001)
    assert holder(client, world, order)["status"] == "ASSIGNED"


def test_shipper_who_declined_is_not_asked_again(client, world):
    rest(client, world, "ship2")
    online(client, world, "ship1", 0.001)
    order = holder(client, world, place(client, world))
    r = client.post(f"{API}/routes/{order['route']['route_id']}/orders/{order['order_id']}/decline", headers=world["ship1"], json={"reason": "xa"})
    assert r.status_code == 200, r.text
    client.post(f"{API}/orders/{order['order_id']}/dispatch", headers=world["nv1"])
    assert holder(client, world, order)["status"] == "CONFIRMED"


def test_silent_shipper_is_not_asked_again(client, world, db):
    online(client, world, "ship1", 0.001)
    online(client, world, "ship2", 0.02)
    order = holder(client, world, place(client, world))
    db.execute("UPDATE routes SET created_at = '2026-01-01T00:00:00+00:00'")
    instant_service.check_unanswered(db)
    assert holder(client, world, order)["shipper"]["full_name"] == "SHIP2"
    rest(client, world, "ship2")
    cancel_route(client, world, holder(client, world, order))
    client.post(f"{API}/orders/{order['order_id']}/dispatch", headers=world["nv1"])
    assert holder(client, world, order)["status"] == "CONFIRMED"


def test_goods_still_on_the_vehicle_count_towards_its_capacity(client, world):
    vehicle(client, world, "SHIP1", 50)
    rest(client, world, "ship2")
    online(client, world, "ship1", 0.001)
    first = holder(client, world, place(client, world, kg=40))
    rid = first["route"]["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    pickup = client.get(f"{API}/routes/{rid}", headers=world["ship1"]).json()["pickups"][0]["pickup_id"]
    client.post(f"{API}/routes/{rid}/pickups/{pickup}/confirm", headers=world["ship1"])
    second = place(client, world, kg=1, lat=10.8100, lng=106.7200)
    assert holder(client, world, second)["status"] == "IN_DELIVERY"
    route = client.get(f"{API}/routes/{rid}", headers=world["ship1"]).json()
    client.post(f"{API}/routes/{rid}/pickups/{route['pickups'][-1]['pickup_id']}/confirm", headers=world["ship1"])
    for lat, lng, at in ((first["lat"], first["lng"], minutes_ago(30)), (10.7990, 106.7100, minutes_ago(10))):
        r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": lat, "lng": lng, "timestamp": at})
        assert r.status_code == 200 and not r.json()["ignored"], r.text
    heavy = place(client, world, kg=45)
    assert holder(client, world, heavy)["status"] == "CONFIRMED"


@pytest.mark.parametrize("gps_is_newer", [True, False])
def test_the_most_recent_position_of_a_shipper_is_used(client, world, db, gps_is_newer):
    old, new = "2026-12-20T01:00:00+00:00", now_iso()
    online(client, world, "ship1", 0.05)
    sid = ids(client, world)["SHIP1"]
    db.execute("INSERT INTO routes(shipper_id, depot_lat, depot_lng, status, created_at) VALUES (?,10.77,106.7,'COMPLETED',?)", (sid, old))
    recent = db.one("SELECT datetime('now', '-60 seconds') AS t")["t"].replace(" ", "T") + "+00:00"
    seen, sent = (recent, new) if gps_is_newer else (new, recent)
    db.execute("UPDATE shippers SET last_seen_at = ? WHERE shipper_id = ?", (seen, sid))
    db.execute("INSERT INTO gps_locations(route_id, shipper_id, lat, lng, recorded_at, created_at) VALUES (1,?,?,?,?,?)",
               (sid, PICK["lat"], PICK["lng"], sent, sent))
    at, known = instant_service._where(db, {"shipper_id": sid, "depot_id": None}, datetime.now(timezone.utc))
    assert known and (at["lat"] == PICK["lat"]) is gps_is_newer
