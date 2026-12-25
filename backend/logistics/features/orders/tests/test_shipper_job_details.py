import pytest

from conftest import free_shipper
from instant_orders import API, ids, place


def _route(client, h, o):
    return client.get(f"{API}/routes/{o['route']['route_id']}", headers=h[o["shipper"]["full_name"].lower()]).json()


def test_stop_tells_the_shipper_what_to_carry_and_whom_to_call(client, world):
    client.put(f"{API}/customers/me", headers=world["kh1"], json={"phone": "0901 234 567"})
    o = place(client, world, note="Tầng 5, gọi bảo vệ", recipient_name=" Chị Lan ", recipient_phone="0912345678", items=[
        {"item_name": "Bánh", "quantity": 2, "weight_kg": 1.5}, {"item_name": "Nước", "quantity": 1, "weight_kg": 4}])
    stop = _route(client, world, o)["stops"][0]
    assert stop["delivery_address"] == "Quận 3" and stop["note"] == "Tầng 5, gọi bảo vệ"
    assert stop["items"] == [{"item_name": "Bánh", "quantity": 2, "weight_kg": 1.5}, {"item_name": "Nước", "quantity": 1, "weight_kg": 4.0}]
    assert (stop["recipient_name"], stop["recipient_phone"]) == ("Chị Lan", "0912345678")
    assert (stop["sender_name"], stop["sender_phone"]) == ("KH1", "0901 234 567")


def test_recipient_is_optional_and_checked(client, world):
    o = place(client, world)
    assert o["recipient_name"] is None and o["recipient_phone"] is None
    r = client.post(f"{API}/orders", headers=world["kh1"], json={"items": [{"item_name": "A"}], "delivery_address": "Q3", "lat": 10.78,
                                                                 "lng": 106.69, "recipient_phone": "abc"})
    assert r.status_code == 422


def test_countdown_only_while_an_automatic_job_waits_for_an_answer(client, world):
    o = place(client, world)
    route = _route(client, world, o)
    assert 290 < route["answer_left_s"] <= 300
    who = world[o["shipper"]["full_name"].lower()]
    client.post(f"{API}/routes/{route['route_id']}/start", headers=who)
    assert _route(client, world, o)["answer_left_s"] is None


def test_no_countdown_when_the_feature_is_off(client, world, monkeypatch):
    from logistics.core import config
    monkeypatch.setattr(config, "ANSWER_MIN", 0)
    assert _route(client, world, place(client, world))["answer_left_s"] is None


def rest(client, h, who, accepting=False):
    r = client.post(f"{API}/shippers/me/accepting", headers=h[who], json={"accepting": accepting})
    assert r.status_code == 200, r.text
    return r.json()


def test_resting_shipper_is_never_given_an_automatic_job(client, world):
    me = client.get(f"{API}/auth/me", headers=world["ship1"]).json()
    assert me["shipper"]["accepting"] is True
    free_shipper(client, world, ids(client, world)["SHIP2"])
    assert rest(client, world, "ship1") == {"accepting": False}
    assert client.get(f"{API}/auth/me", headers=world["ship1"]).json()["shipper"]["accepting"] is False
    o = place(client, world)
    assert o["status"] == "CONFIRMED" and o["shipper"] is None
    assert any("tạm nghỉ" in n["message"] for n in client.get(f"{API}/notifications", headers=world["nv1"]).json())
    client.post(f"{API}/shippers/me/location", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009})
    assert client.get(f"{API}/orders/{o['order_id']}", headers=world["kh1"]).json()["shipper"] is None
    rest(client, world, "ship1", True)
    assert client.get(f"{API}/orders/{o['order_id']}", headers=world["kh1"]).json()["shipper"]["full_name"] == "SHIP1"


def test_running_shipper_who_rests_gets_no_extra_job(client, world):
    free_shipper(client, world, ids(client, world)["SHIP2"])
    a = place(client, world)
    rid = a["route"]["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    pid = client.get(f"{API}/routes/{rid}", headers=world["ship1"]).json()["pickups"][0]["pickup_id"]
    client.post(f"{API}/routes/{rid}/pickups/{pid}/confirm", headers=world["ship1"])
    rest(client, world, "ship1")
    assert place(client, world, who="kh2")["shipper"] is None


def _warehouse_order(client, h):
    o = client.post(f"{API}/orders", headers=h["kh1"], json={"items": [{"item_name": "A", "weight_kg": 1}], "delivery_address": "Q3",
                                                             "lat": 10.7869, "lng": 106.6959}).json()
    client.post(f"{API}/orders/{o['order_id']}/confirm", headers=h["nv1"])
    return o["order_id"]


def _propose(client, h, **extra):
    return client.post(f"{API}/dispatch-decisions", headers=h["nv1"], json={
        "order_ids": [_warehouse_order(client, h)], "depot": {"lat": 10.7769, "lng": 106.7009}, **extra})


def test_manager_sees_who_is_resting_and_proposal_skips_them(client, world):
    people = ids(client, world)
    rest(client, world, "ship1")
    listed = {s["full_name"]: s["accepting"] for s in client.get(f"{API}/shippers", headers=world["nv1"]).json()}
    assert listed == {"SHIP1": 0, "SHIP2": 1}
    p = _propose(client, world).json()
    assert [r["shipper_name"] for r in p["routes"]] == ["SHIP2"]
    assert any("SHIP1" in w and "nghỉ" in w for w in p["warnings"])
    p = _propose(client, world, shipper_ids=[people["SHIP1"]]).json()
    assert p["routes"][0]["shipper_name"] == "SHIP1" and "nghỉ" in " ".join(p["routes"][0]["reasons"])


def test_everybody_resting_is_said_plainly(client, world):
    rest(client, world, "ship1")
    rest(client, world, "ship2")
    r = _propose(client, world)
    assert r.status_code == 422 and "nghỉ" in r.json()["detail"]


@pytest.mark.parametrize("who,code", [("kh1", 403), ("nv1", 403)])
def test_only_shippers_switch_their_own_state(client, world, who, code):
    assert client.post(f"{API}/shippers/me/accepting", headers=world[who], json={"accepting": False}).status_code == code


def test_place_that_cannot_be_real_is_refused(client, world):
    r = client.post(f"{API}/shippers/me/location", headers=world["ship1"], json={"lat": 0, "lng": 0})
    assert r.status_code == 422
    r = client.post(f"{API}/shippers/me/location", headers=world["ship1"], json={"lat": 48.85, "lng": 2.35})
    assert r.status_code == 422


def test_place_on_a_bridge_is_fine_and_service_area_is_respected(client, world, monkeypatch):
    river = {"lat": 10.772, "lng": 106.708}
    from logistics.features.places import geo_quality
    if geo_quality.enabled():
        assert geo_quality.check_delivery_point(**river).reason == "in_water"
    assert client.post(f"{API}/shippers/me/location", headers=world["ship1"], json=river).status_code == 200
    monkeypatch.setenv("EXT_SERVICE_PROVINCES", "Thành phố Hồ Chí Minh")
    r = client.post(f"{API}/shippers/me/location", headers=world["ship1"], json={"lat": 21.0285, "lng": 105.8542})
    assert r.status_code == 422 and "ngoài khu vực" in r.json()["detail"]
