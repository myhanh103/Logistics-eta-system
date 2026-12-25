import pytest

from conftest import give_vehicle
from instant_orders import API, DROP, ids, notes, place

ORDER = {"items": [{"item_name": "Hàng"}], "delivery_address": "Quận 3", **DROP}


def _item(**kw):
    return {**ORDER, "items": [{"item_name": "Hàng", **kw}]}


def _say(r):
    assert r.status_code == 422, r.text
    return "; ".join(e["msg"] for e in r.json()["detail"])


@pytest.mark.parametrize("body,said", [
    (_item(quantity=-3), "Số lượng: phải từ 1 trở lên"),
    (_item(quantity=0), "Số lượng: phải từ 1 trở lên"),
    (_item(quantity=2.5), "Số lượng: phải là số nguyên"),
    (_item(quantity=99999), "Số lượng: không được quá 10000"),
    (_item(weight_kg=-5), "Cân nặng: phải từ 0 trở lên"),
    (_item(item_name=""), "Tên hàng: không được để trống"),
    (_item(item_name="   "), "Tên hàng: không được để trống"),
    (_item(item_name="x" * 300), "Tên hàng: tối đa 120 ký tự"),
    ({**ORDER, "note": "x" * 501}, "Ghi chú: tối đa 500 ký tự"),
    ({**ORDER, "recipient_phone": "abc"}, "Số điện thoại cần 8 đến 15 chữ số"),
    ({**ORDER, "items": []}, "Món hàng: cần ít nhất 1 mục"),
    ({k: v for k, v in ORDER.items() if k != "items"}, "Món hàng: còn thiếu"),
])
def test_order_errors_name_the_field_in_vietnamese(client, world, body, said):
    assert _say(client.post(f"{API}/orders", headers=world["kh1"], json=body)) == said


def test_password_is_never_sent_back(client):
    r = client.post(f"{API}/auth/register", json={"username": "ab", "password": "bimat12", "full_name": "A"})
    said = _say(r)
    assert "Mật khẩu: cần ít nhất 8 ký tự" in said and "Tên đăng nhập: cần ít nhất 3 ký tự" in said
    assert "bimat12" not in r.text and "input" not in r.text
    r = client.post(f"{API}/auth/login", json={"username": "ab", "password": {"x": "bimat12"}})
    assert r.status_code == 422 and "bimat12" not in r.text
    r = client.post(f"{API}/auth/login", content='{"password": "bimat12", hỏng'.encode(), headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "bimat12" not in r.text


def test_custom_messages_stay_readable(client, world):
    r = client.post(f"{API}/routes/1/orders/1/fail", headers=world["ship1"], json={"reason_code": "OTHER"})
    assert _say(r).startswith("Cần chọn lý do chuẩn")


def test_address_cannot_be_blanked(client, world):
    o = client.post(f"{API}/orders", headers=world["kh1"], json=ORDER).json()
    for blank in ("", "  "):
        assert "Địa chỉ giao" in _say(client.put(f"{API}/orders/{o['order_id']}", headers=world["kh1"], json={"delivery_address": blank}))
    assert client.get(f"{API}/orders/{o['order_id']}", headers=world["kh1"]).json()["delivery_address"] == "Quận 3"


def test_cancel_refusal_matches_the_rule(client, world):
    o = place(client, world)
    who = world[o["shipper"]["full_name"].lower()]
    client.post(f"{API}/routes/{o['route']['route_id']}/start", headers=who)
    r = client.post(f"{API}/orders/{o['order_id']}/cancel", headers=world["kh1"], json={})
    assert r.status_code == 409 and "Đang giao" in r.json()["detail"] and "chưa phân công" not in r.json()["detail"]


def test_customer_is_told_when_nothing_can_carry_the_goods(client, world):
    for name, sid in ids(client, world).items():
        give_vehicle(client, world, sid, f"NHO-{name}", "MOTORBIKE", 30)
    for v in client.get(f"{API}/vehicles", headers=world["nv1"]).json():
        if v["capacity_kg"] is None:
            assert client.delete(f"{API}/vehicles/{v['vehicle_id']}", headers=world["nv1"]).status_code == 204
    o = place(client, world, kg=500)
    assert "500 kg" in o["waiting_note"] and "30 kg" in o["waiting_note"]
    said = [n["message"] for n in notes(client, world, "kh1") if n["type"] == "ORDER_WAITING"]
    assert len(said) == 1 and "500 kg" in said[0]
    client.post(f"{API}/vehicles", headers=world["nv1"], json={"plate_number": "TO-1", "vehicle_type": "TRUCK", "capacity_kg": 1000})
    assert client.get(f"{API}/orders/{o['order_id']}", headers=world["kh1"]).json()["waiting_note"] is None


def test_normal_waiting_order_has_no_weight_note(client, world):
    for _ in range(3):
        o = place(client, world)
    assert o["status"] == "CONFIRMED" and o["waiting_note"] is None


def test_delivered_order_shows_when_and_by_whom(client, world):
    o = place(client, world)
    assert o["delivered"] is None
    who, rid = world[o["shipper"]["full_name"].lower()], o["route"]["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=who)
    pid = client.get(f"{API}/routes/{rid}", headers=who).json()["pickups"][0]["pickup_id"]
    client.post(f"{API}/routes/{rid}/pickups/{pid}/confirm", headers=who)
    client.post(f"{API}/routes/{rid}/orders/{o['order_id']}/deliver", headers=who)
    done = client.get(f"{API}/orders/{o['order_id']}", headers=world["kh1"]).json()
    assert done["delivered"]["shipper_name"] == o["shipper"]["full_name"] and done["delivered"]["at"]
    assert done["shipper"] is None


def test_redelivered_order_whose_goods_left_the_sender_is_a_warehouse_order(client, world):
    o = place(client, world)
    assert o["waiting_for_pickup"] is True
    who, rid = world[o["shipper"]["full_name"].lower()], o["route"]["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=who)
    pid = client.get(f"{API}/routes/{rid}", headers=who).json()["pickups"][0]["pickup_id"]
    client.post(f"{API}/routes/{rid}/pickups/{pid}/confirm", headers=who)
    client.post(f"{API}/routes/{rid}/orders/{o['order_id']}/fail", headers=who, json={"reason_code": "CUSTOMER_UNAVAILABLE"})
    again = client.post(f"{API}/orders/{o['order_id']}/redeliver", headers=world["nv1"], json={}).json()
    assert again["status"] == "CONFIRMED" and again["waiting_for_pickup"] is False and again["waiting_note"] is None
    r = client.post(f"{API}/dispatch-decisions", headers=world["nv1"], json={"order_ids": [o["order_id"]], "depot": {"lat": 10.7769, "lng": 106.7009}})
    assert r.status_code == 201 and r.json()["routes"]
