import pytest

from conftest import free_shipper, give_vehicle
from instant_orders import API, PICK, DROP, place, online, notes, ids, LINE


def test_order_goes_straight_to_the_nearest_shipper_without_approval(client, world):
    online(client, world, "ship1", 0.05)
    online(client, world, "ship2", 0.003)
    o = place(client, world)
    assert o["status"] == "ASSIGNED" and o["shipper"]["full_name"] == "SHIP2"
    route = client.get(f"{API}/routes/{o['route']['route_id']}", headers=world["nv1"]).json()
    assert [(p["lat"], p["lng"]) for p in route["pickups"]] == [(PICK["lat"], PICK["lng"])]
    assert route["pickups"][0]["address"] == "Chợ Bến Thành"
    assert any(n["type"] == "ASSIGNMENT" for n in notes(client, world, "ship2"))
    assert any(n["type"] == "NEW_ORDER" and "SHIP2" in n["message"] for n in notes(client, world, "nv1"))
    saved = client.get(f"{API}/dispatch-decisions", headers=world["nv1"]).json()[0]
    assert saved["kind"] == "AUTO" and saved["status"] == "APPROVED" and saved["reasons"]


def test_full_trip_needs_pickup_before_delivery(client, world):
    o = place(client, world)
    rid, who = o["route"]["route_id"], world["ship1" if o["shipper"]["full_name"] == "SHIP1" else "ship2"]
    assert client.post(f"{API}/routes/{rid}/start", headers=who).status_code == 200
    early = client.post(f"{API}/routes/{rid}/orders/{o['order_id']}/deliver", headers=who)
    assert early.status_code == 409 and "xe hỏng" not in early.json()["detail"]
    pid = client.get(f"{API}/routes/{rid}", headers=who).json()["pickups"][0]["pickup_id"]
    assert client.post(f"{API}/routes/{rid}/pickups/{pid}/confirm", headers=who).status_code == 200
    assert any("đã lấy hàng" in n["message"].lower() for n in notes(client, world, "kh1"))
    assert client.post(f"{API}/routes/{rid}/orders/{o['order_id']}/deliver", headers=who).status_code == 200
    assert client.get(f"{API}/orders/{o['order_id']}", headers=world["kh1"]).json()["status"] == "DELIVERED"


def test_nobody_free_then_the_first_shipper_to_free_up_gets_it(client, world):
    first, second, third = (place(client, world) for _ in range(3))
    assert {first["shipper"]["full_name"], second["shipper"]["full_name"]} == {"SHIP1", "SHIP2"}
    assert third["status"] == "CONFIRMED" and third["shipper"] is None
    assert any(n["type"] == "ORDER_WAITING" for n in notes(client, world, "nv1"))
    assert any(n["type"] == "ORDER_WAITING" for n in notes(client, world, "kh1"))
    assert client.post(f"{API}/orders/{first['order_id']}/cancel", headers=world["kh1"], json={}).status_code == 200
    now = client.get(f"{API}/orders/{third['order_id']}", headers=world["kh1"]).json()
    assert now["status"] == "ASSIGNED" and now["shipper"]["full_name"] == first["shipper"]["full_name"]


def test_too_heavy_for_everyone_tells_the_manager_why(client, world):
    for n, s in ids(client, world).items():
        give_vehicle(client, world, s, f"NHO-{n}", "MOTORBIKE", 5)
    o = place(client, world, kg=50)
    assert o["status"] == "CONFIRMED"
    assert any("tải" in n["message"] for n in notes(client, world, "nv1") if n["type"] == "ORDER_WAITING")


def test_no_vehicle_at_all_says_so(client, world):
    for s in ids(client, world).values():
        free_shipper(client, world, s)
    place(client, world)
    assert any("gán xe" in n["message"] for n in notes(client, world, "nv1") if n["type"] == "ORDER_WAITING")


def test_cancelled_route_goes_to_someone_else(client, world):
    o = place(client, world)
    assert client.post(f"{API}/routes/{o['route']['route_id']}/cancel", headers=world["nv1"], json={"reason": "shipper ốm"}).status_code == 200
    now = client.get(f"{API}/orders/{o['order_id']}", headers=world["kh1"]).json()
    assert now["status"] == "ASSIGNED" and now["shipper"]["full_name"] != o["shipper"]["full_name"]


def test_running_shipper_nearby_beats_an_idle_one_far_away(client, world):
    online(client, world, "ship1", 0.002)
    online(client, world, "ship2", 0.12)
    a = place(client, world)
    rid = a["route"]["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    pid = client.get(f"{API}/routes/{rid}", headers=world["ship1"]).json()["pickups"][0]["pickup_id"]
    client.post(f"{API}/routes/{rid}/pickups/{pid}/confirm", headers=world["ship1"])
    b = place(client, world, who="kh2")
    assert b["route"]["route_id"] == rid and b["status"] == "IN_DELIVERY"
    assert "xe hỏng" not in " ".join(n["title"] + n["message"] for n in notes(client, world, "ship1")).lower()


def test_goods_at_the_sender_cannot_be_routed_from_a_warehouse(client, world, monkeypatch):
    from logistics.core import config
    monkeypatch.setattr(config, "AUTO_DISPATCH", False)
    o = place(client, world)
    assert o["status"] == "NEW"
    client.post(f"{API}/orders/{o['order_id']}/confirm", headers=world["nv1"])
    sid = ids(client, world)["SHIP1"]
    r = client.post(f"{API}/routes", headers=world["nv1"], json={"shipper_id": sid, "order_ids": [o["order_id"]], "depot": PICK, "optimize": False})
    assert r.status_code == 409 and "lấy hàng" in r.json()["detail"]
    r = client.post(f"{API}/dispatch-decisions", headers=world["nv1"], json={"order_ids": [o["order_id"]], "depot": PICK})
    assert r.status_code == 409
    r = client.post(f"{API}/orders/{o['order_id']}/dispatch", headers=world["nv1"])
    assert r.status_code == 200 and r.json()["status"] == "ASSIGNED"
    assert client.post(f"{API}/orders/{o['order_id']}/dispatch", headers=world["kh1"]).status_code == 403


def test_warehouse_order_still_waits_but_now_the_manager_is_told(client, world):
    r = client.post(f"{API}/orders", headers=world["kh1"], json={"items": [{"item_name": "A"}], "delivery_address": "Quận 3", **DROP})
    assert r.json()["status"] == "NEW"
    assert any(n["type"] == "NEW_ORDER" and "xác nhận" in n["message"] for n in notes(client, world, "nv1"))


@pytest.mark.parametrize("bad", [{"pickup_lat": None}, {"pickup_lat": 0, "pickup_lng": 0}, {"pickup_lat": DROP["lat"], "pickup_lng": DROP["lng"]},
                                 {"pickup_address": " "}])
def test_bad_pickup_is_rejected(client, world, bad):
    r = client.post(f"{API}/orders", headers=world["kh1"], json={
        "items": [{"item_name": "A"}], "delivery_address": "Quận 3", **DROP, "pickup_address": "X", "pickup_lat": PICK["lat"], "pickup_lng": PICK["lng"], **bad})
    assert r.status_code == 422, r.text


def test_customer_can_pick_another_road_and_the_shipper_sees_it(client, world, monkeypatch):
    from logistics.features.tracking import eta_gateway as eta_gateway
    monkeypatch.setattr(eta_gateway, "route_options", lambda a, b, at: [
        {"route_id": "R01", "distance_km": 2.0, "duration_min": 8.0, "geometry": LINE, "recommended": True},
        {"route_id": "R02", "distance_km": 2.4, "duration_min": 9.0, "geometry": LINE, "recommended": False}])
    r = client.post(f"{API}/route-options", headers=world["kh1"], json={"origin": PICK, "destination": DROP})
    assert r.status_code == 200 and [x["route_id"] for x in r.json()["options"]] == ["R01", "R02"]
    pick = r.json()["options"][1]
    o = place(client, world, route_choice={k: pick[k] for k in ("distance_km", "duration_min", "geometry")})
    stop = client.get(f"{API}/routes/{o['route']['route_id']}", headers=world["nv1"]).json()["stops"][0]
    assert stop["route_choice"]["distance_km"] == 2.4 and stop["route_choice"]["geometry"] == LINE
    far = {"type": "LineString", "coordinates": [[105.8, 21.0], [105.9, 21.1]]}
    r = client.post(f"{API}/orders", headers=world["kh1"], json={
        "items": [{"item_name": "A"}], "delivery_address": "Q3", **DROP, "pickup_address": "X", "pickup_lat": PICK["lat"], "pickup_lng": PICK["lng"],
        "route_choice": {"distance_km": 1, "duration_min": 1, "geometry": far}})
    assert r.status_code == 422


def test_route_options_when_the_map_is_down(client, world):
    r = client.post(f"{API}/route-options", headers=world["kh1"], json={"origin": PICK, "destination": DROP})
    assert r.status_code == 200 and r.json()["options"] == [] and r.json()["note"]


def test_only_shippers_report_their_place(client, world):
    assert client.post(f"{API}/shippers/me/location", headers=world["kh1"], json=PICK).status_code == 403


def test_giving_a_shipper_a_vehicle_picks_up_waiting_orders(client, world):
    people = ids(client, world)
    for s in people.values():
        free_shipper(client, world, s)
    o = place(client, world)
    assert o["shipper"] is None
    give_vehicle(client, world, people["SHIP1"], "MOI-1")
    now = client.get(f"{API}/orders/{o['order_id']}", headers=world["kh1"]).json()
    assert now["shipper"]["full_name"] == "SHIP1"
