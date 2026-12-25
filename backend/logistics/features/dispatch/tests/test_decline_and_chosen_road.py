from datetime import datetime, timedelta, timezone

from conftest import free_shipper
from instant_orders import API, DROP, PICK, ids, notes, online, place


def _decline(client, h, who, o, reason="Đang kẹt việc nhà"):
    return client.post(f"{API}/routes/{o['route']['route_id']}/orders/{o['order_id']}/decline", headers=h[who], json={"reason": reason})


def _who(o):
    return o["shipper"]["full_name"].lower()


def _again(client, h, o):
    return client.get(f"{API}/orders/{o['order_id']}", headers=h["kh1"]).json()


def test_declined_order_goes_to_the_next_shipper_and_never_comes_back(client, world, db):
    o = place(client, world)
    first = _who(o)
    assert _decline(client, world, first, o).status_code == 200
    now = _again(client, world, o)
    assert now["status"] == "ASSIGNED" and _who(now) != first
    assert db.one("SELECT status FROM shippers WHERE shipper_id = ?", (ids(client, world)[first.upper()],))["status"] == "AVAILABLE"
    assert any(n["type"] == "ORDER_DECLINED" and "Đang kẹt việc nhà" in n["message"] for n in notes(client, world, "nv1"))
    assert _decline(client, world, _who(now), now).status_code == 200
    last = _again(client, world, o)
    assert last["status"] == "CONFIRMED" and last["shipper"] is None
    assert any(n["type"] == "ORDER_WAITING" for n in notes(client, world, "nv1"))


def test_cannot_decline_someone_elses_order_or_after_pickup(client, world):
    o = place(client, world)
    me, other = _who(o), "ship2" if _who(o) == "ship1" else "ship1"
    assert _decline(client, world, other, o).status_code == 403
    assert _decline(client, world, "nv1", o).status_code == 403
    rid = o["route"]["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world[me])
    pid = client.get(f"{API}/routes/{rid}", headers=world[me]).json()["pickups"][0]["pickup_id"]
    client.post(f"{API}/routes/{rid}/pickups/{pid}/confirm", headers=world[me])
    r = _decline(client, world, me, o)
    assert r.status_code == 409 and "đã lấy" in r.json()["detail"].lower()


def test_declining_an_order_added_on_the_way_keeps_the_rest_of_the_trip(client, world):
    from logistics.features.tracking import eta_gateway as legacy
    online(client, world, "ship1", 0.002)
    online(client, world, "ship2", 0.12)
    a = place(client, world)
    rid = a["route"]["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    pid = client.get(f"{API}/routes/{rid}", headers=world["ship1"]).json()["pickups"][0]["pickup_id"]
    client.post(f"{API}/routes/{rid}/pickups/{pid}/confirm", headers=world["ship1"])
    b = place(client, world)
    assert b["route"]["route_id"] == rid
    assert _decline(client, world, "ship1", b).status_code == 200
    route = client.get(f"{API}/routes/{rid}", headers=world["ship1"]).json()
    assert route["status"] == "IN_PROGRESS" and [s["order_id"] for s in route["stops"] if s["status"] == "PENDING"] == [a["order_id"]]
    assert all(p["confirmed_at"] for p in route["pickups"])
    assert [s["order_id"] for s in legacy.get_trip(route["trip_id"])["stops"] if s["status"] == "PENDING"] == [a["order_code"]]
    assert _who(_again(client, world, b)) == "ship2"


def _late(db, o):
    old = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat(timespec="seconds")
    db.execute("UPDATE routes SET created_at = ? WHERE route_id = ?", (old, o["route"]["route_id"]))


def test_no_answer_moves_the_order_to_someone_else(client, world, db):
    from logistics.features.dispatch.instant_service import check_unanswered
    o = place(client, world)
    check_unanswered(db)
    assert _who(_again(client, world, o)) == _who(o)
    _late(db, o)
    check_unanswered(db)
    now = _again(client, world, o)
    assert now["status"] == "ASSIGNED" and _who(now) != _who(o)


def test_no_answer_and_nobody_else_keeps_the_shipper_and_warns_once(client, world, db):
    from logistics.features.dispatch.instant_service import check_unanswered
    free_shipper(client, world, ids(client, world)["SHIP2"])
    o = place(client, world)
    assert _who(o) == "ship1"
    _late(db, o)
    check_unanswered(db)
    check_unanswered(db)
    assert _who(_again(client, world, o)) == "ship1"
    assert len([n for n in notes(client, world, "nv1") if n["type"] == "NO_ANSWER"]) == 1
    assert len([n for n in notes(client, world, "ship1") if n["type"] == "NO_ANSWER"]) == 1


def test_started_trip_is_never_taken_away(client, world, db):
    from logistics.features.dispatch.instant_service import check_unanswered
    o = place(client, world)
    client.post(f"{API}/routes/{o['route']['route_id']}/start", headers=world[_who(o)])
    _late(db, o)
    check_unanswered(db)
    assert _who(_again(client, world, o)) == _who(o)


DETOUR = {"lat": 10.7769, "lng": 106.6759}


def _drive(client, world, choice):
    extra = {"route_choice": {"distance_km": 6.0, "duration_min": 20.0, "geometry": {"type": "LineString", "coordinates": [
        [PICK["lng"], PICK["lat"]], [DETOUR["lng"], DETOUR["lat"]], [DROP["lng"], DROP["lat"]]]}}} if choice else {}
    o = place(client, world, **extra)
    rid, who = o["route"]["route_id"], world[_who(o)]
    client.post(f"{API}/routes/{rid}/start", headers=who)
    pid = client.get(f"{API}/routes/{rid}", headers=who).json()["pickups"][0]["pickup_id"]
    client.post(f"{API}/routes/{rid}/pickups/{pid}/confirm", headers=who)
    return o, rid, who


def _gps(client, rid, who, at, minutes):
    t = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    r = client.post(f"{API}/routes/{rid}/gps", headers=who, json={"lat": at["lat"], "lng": at["lng"], "timestamp": t})
    assert r.status_code == 200 and not r.json()["ignored"], r.text
    return r.json()


def test_eta_follows_the_road_the_customer_picked(client, world):
    plain, r1, w1 = _drive(client, world, False)
    picked, r2, w2 = _drive(client, world, True)
    a, b = _gps(client, r1, w1, PICK, 20), _gps(client, r2, w2, PICK, 20)
    assert b["updated_eta_min"] > a["updated_eta_min"] * 2
    assert b["next_stop"] == picked["order_code"]
    live = client.get(f"{API}/routes/{r2}", headers=w2).json()["live"]
    assert live["current_eta_min"] == b["updated_eta_min"]
    assert [e["order_id"] for e in live["stop_etas"]] == [picked["order_code"]]
    assert _again(client, world, picked)["eta"]["eta_min"] == b["updated_eta_min"]


def test_shipper_who_skips_the_picked_road_is_not_sent_back(client, world):
    o, rid, who = _drive(client, world, True)
    _gps(client, rid, who, PICK, 20)
    close = {"lat": DROP["lat"] - 0.003, "lng": DROP["lng"]}
    r = _gps(client, rid, who, close, 5)
    assert r["updated_eta_min"] < 3 and r["next_stop"] == o["order_code"]
    done = client.post(f"{API}/routes/{rid}/orders/{o['order_id']}/deliver", headers=who)
    assert done.status_code == 200 and done.json()["status"] == "COMPLETED"
