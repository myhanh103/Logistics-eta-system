from conftest import free_shipper

from instant_orders import ids, notes, place

API = "/ext/api"


def _vehicle(client, h, plate="59x1-111", vehicle_type="MOTORBIKE", kg=40):
    return client.put(f"{API}/shippers/me/vehicle", headers=h, json={"plate_number": plate, "vehicle_type": vehicle_type, "capacity_kg": kg})


def test_every_role_edits_own_name_and_phone_only(client, world):
    for who in ("admin", "nv1", "ship1", "kh1"):
        before = client.get(f"{API}/auth/me", headers=world[who]).json()
        r = client.put(f"{API}/auth/me", headers=world[who], json={"full_name": f"  Tên {who} ", "phone": "0901234567", "role": "admin", "username": "x"})
        assert r.status_code == 200, r.text
        now = client.get(f"{API}/auth/me", headers=world[who]).json()
        assert (now["full_name"], now["phone"]) == (f"Tên {who}", "0901234567")
        assert (now["role"], now["username"]) == (before["role"], before["username"])
    assert client.put(f"{API}/auth/me", headers=world["kh1"], json={"full_name": "  "}).status_code == 422
    assert client.put(f"{API}/auth/me", json={"full_name": "A"}).status_code == 401
    client.put(f"{API}/auth/me", headers=world["kh1"], json={"full_name": "Lan"})
    assert client.get(f"{API}/auth/me", headers=world["kh1"]).json()["phone"] == "0901234567"
    client.put(f"{API}/auth/me", headers=world["kh1"], json={"full_name": "Lan", "phone": ""})
    assert not client.get(f"{API}/auth/me", headers=world["kh1"]).json()["phone"]
    assert any(e["action"] == "PROFILE_UPDATED" for e in client.get(f"{API}/audit-log", headers=world["admin"]).json())


def test_shipper_without_vehicle_declares_one_and_gets_the_waiting_order_at_once(client, world):
    for s in ids(client, world).values():
        free_shipper(client, world, s)
    order = place(client, world)
    assert order["status"] == "CONFIRMED"
    assert client.get(f"{API}/auth/me", headers=world["ship1"]).json()["shipper"]["vehicle"] is None

    assert _vehicle(client, world["ship1"]).status_code == 200
    mine = client.get(f"{API}/auth/me", headers=world["ship1"]).json()["shipper"]["vehicle"]
    assert (mine["plate_number"], mine["vehicle_type"], mine["capacity_kg"], mine["status"]) == ("59X1-111", "MOTORBIKE", 40, "ACTIVE")
    now = client.get(f"{API}/orders/{order['order_id']}", headers=world["kh1"]).json()
    assert now["status"] == "ASSIGNED" and now["shipper"]["full_name"] == "SHIP1"
    assert any(n["type"] == "VEHICLE_DECLARED" and "59X1-111" in n["message"] for n in notes(client, world, "nv1"))


def test_declaring_cannot_take_or_change_a_managed_vehicle(client, world):
    assert _vehicle(client, world["ship1"]).status_code == 409
    sid = ids(client, world)["SHIP1"]
    free_shipper(client, world, sid)
    taken = client.get(f"{API}/vehicles", headers=world["nv1"]).json()
    other = next(v for v in taken if v["assigned_shipper_id"])
    assert _vehicle(client, world["ship1"], other["plate_number"]).status_code == 409
    idle = next(v for v in taken if not v["assigned_shipper_id"])
    assert _vehicle(client, world["ship1"], idle["plate_number"]).status_code == 409
    assert _vehicle(client, world["kh1"]).status_code == 403
    assert _vehicle(client, world["ship1"], kg=0).status_code == 422
