"""P1 (audit 12/2026): Fleet management (xe) + Driver/Staff management đầy đủ (khoá/mở khoá,
sửa hồ sơ, xem workload shipper)."""

from conftest import PASSWORD

API = "/ext/api"
DEPOT = {"lat": 10.7769, "lng": 106.7009}


def _shipper_id(client, h, username="ship1"):
    rows = client.get(f"{API}/shippers", headers=h["nv1"]).json()
    return next(r["shipper_id"] for r in rows if r["full_name"] == username.upper())


def _confirmed_order(client, h, weight_kg, user="kh1", lat=10.7800, lng=106.7020):
    body = {
        "items": [{"item_name": "Hàng", "quantity": 1, "weight_kg": weight_kg}],
        "delivery_address": "Quận 1",
        "lat": lat,
        "lng": lng,
    }
    o = client.post(f"{API}/orders", headers=h[user], json=body)
    assert o.status_code == 201, o.text
    oid = o.json()["order_id"]
    assert client.post(f"{API}/orders/{oid}/confirm", headers=h["nv1"]).status_code == 200
    return oid


# ------------------------------------------------------------------- Fleet (xe)
def test_vehicle_crud_and_role_guard(client, world):
    # khách hàng/shipper không được quản lý xe
    assert client.post(f"{API}/vehicles", headers=world["kh1"],
                       json={"plate_number": "59a1-12345", "vehicle_type": "VAN"}).status_code == 403
    r = client.post(f"{API}/vehicles", headers=world["nv1"],
                    json={"plate_number": "59a1-12345", "vehicle_type": "VAN", "capacity_kg": 500})
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["plate_number"] == "59A1-12345" and v["status"] == "ACTIVE" and v["assigned_shipper_id"] is None

    # trùng biển số (không phân biệt hoa thường/khoảng trắng) -> 409
    dup = client.post(f"{API}/vehicles", headers=world["nv1"],
                      json={"plate_number": " 59a1-12345 ", "vehicle_type": "TRUCK"})
    assert dup.status_code == 409

    got = client.get(f"{API}/vehicles/{v['vehicle_id']}", headers=world["nv1"])
    assert got.status_code == 200 and got.json()["vehicle_id"] == v["vehicle_id"]
    assert client.get(f"{API}/vehicles/99999", headers=world["nv1"]).status_code == 404

    upd = client.put(f"{API}/vehicles/{v['vehicle_id']}", headers=world["nv1"],
                     json={"status": "MAINTENANCE", "note": "bao duong dinh ky"})
    assert upd.status_code == 200 and upd.json()["status"] == "MAINTENANCE"

    lst = client.get(f"{API}/vehicles", headers=world["nv1"], params={"status": "MAINTENANCE"}).json()
    assert any(x["vehicle_id"] == v["vehicle_id"] for x in lst)


def test_vehicle_assign_unassign_rules(client, world):
    sid1 = _shipper_id(client, world, "ship1")
    sid2 = _shipper_id(client, world, "ship2")
    v1 = client.post(f"{API}/vehicles", headers=world["nv1"],
                     json={"plate_number": "V1", "vehicle_type": "MOTORBIKE"}).json()
    v2 = client.post(f"{API}/vehicles", headers=world["nv1"],
                     json={"plate_number": "V2", "vehicle_type": "MOTORBIKE"}).json()

    r = client.post(f"{API}/vehicles/{v1['vehicle_id']}/assign", headers=world["nv1"], json={"shipper_id": sid1})
    assert r.status_code == 200 and r.json()["assigned_shipper_id"] == sid1

    # shipper đã có xe -> gán xe khác cho cùng shipper phải bị chặn
    conflict = client.post(f"{API}/vehicles/{v2['vehicle_id']}/assign", headers=world["nv1"], json={"shipper_id": sid1})
    assert conflict.status_code == 409

    # xe đã gán cho ship1 -> gán tiếp cho ship2 cũng bị chặn (phải unassign trước)
    conflict2 = client.post(f"{API}/vehicles/{v1['vehicle_id']}/assign", headers=world["nv1"], json={"shipper_id": sid2})
    assert conflict2.status_code == 409

    # xe bảo trì không gán được
    client.put(f"{API}/vehicles/{v2['vehicle_id']}", headers=world["nv1"], json={"status": "MAINTENANCE"})
    assert client.post(f"{API}/vehicles/{v2['vehicle_id']}/assign", headers=world["nv1"],
                       json={"shipper_id": sid2}).status_code == 409

    # xoá xe đang gán -> chặn; gỡ gán rồi xoá được
    assert client.delete(f"{API}/vehicles/{v1['vehicle_id']}", headers=world["nv1"]).status_code == 409
    un = client.post(f"{API}/vehicles/{v1['vehicle_id']}/unassign", headers=world["nv1"])
    assert un.status_code == 200 and un.json()["assigned_shipper_id"] is None
    assert client.delete(f"{API}/vehicles/{v1['vehicle_id']}", headers=world["nv1"]).status_code == 204
    assert client.get(f"{API}/vehicles/{v1['vehicle_id']}", headers=world["nv1"]).status_code == 404

    # v2 vẫn đang MAINTENANCE nên vẫn không gán được, dù ship1 giờ đã rảnh
    still_blocked = client.post(f"{API}/vehicles/{v2['vehicle_id']}/assign", headers=world["nv1"],
                                json={"shipper_id": sid1})
    assert still_blocked.status_code == 409


def test_route_creation_blocked_when_orders_exceed_assigned_vehicle_capacity(client, world):
    sid = _shipper_id(client, world, "ship1")
    vehicle = client.post(f"{API}/vehicles", headers=world["nv1"],
                          json={"plate_number": "CAP1", "vehicle_type": "MOTORBIKE", "capacity_kg": 10}).json()
    client.post(f"{API}/vehicles/{vehicle['vehicle_id']}/assign", headers=world["nv1"], json={"shipper_id": sid})

    heavy = _confirmed_order(client, world, weight_kg=7)
    heavy2 = _confirmed_order(client, world, weight_kg=6)  # 7 + 6 = 13 kg > 10 kg
    over = client.post(f"{API}/routes", headers=world["nv1"], json={
        "shipper_id": sid, "order_ids": [heavy, heavy2], "depot": DEPOT, "optimize": False})
    assert over.status_code == 422
    assert "tải trọng" in over.json()["detail"]

    # đơn đã CONFIRMED không bị ASSIGNED oan khi route bị chặn bởi capacity
    assert client.get(f"{API}/orders/{heavy}", headers=world["nv1"]).json()["status"] == "CONFIRMED"


def test_route_creation_allowed_within_capacity_or_without_capacity_data(client, world):
    sid = _shipper_id(client, world, "ship1")
    light = _confirmed_order(client, world, weight_kg=3)

    # chưa gán xe nào cho shipper -> không có dữ liệu tải trọng để kiểm tra, không chặn
    ok_no_vehicle = client.post(f"{API}/routes", headers=world["nv1"], json={
        "shipper_id": sid, "order_ids": [light], "depot": DEPOT, "optimize": False})
    assert ok_no_vehicle.status_code == 201

    sid2 = _shipper_id(client, world, "ship2")
    vehicle = client.post(f"{API}/vehicles", headers=world["nv1"],
                          json={"plate_number": "CAP2", "vehicle_type": "VAN", "capacity_kg": 100}).json()
    client.post(f"{API}/vehicles/{vehicle['vehicle_id']}/assign", headers=world["nv1"], json={"shipper_id": sid2})
    light2 = _confirmed_order(client, world, weight_kg=3, user="kh2")
    ok_within = client.post(f"{API}/routes", headers=world["nv1"], json={
        "shipper_id": sid2, "order_ids": [light2], "depot": DEPOT, "optimize": False})
    assert ok_within.status_code == 201


# -------------------------------------------------------- Driver/Staff management
def test_shipper_lock_unlock_blocks_login(client, world):
    sid = _shipper_id(client, world, "ship1")
    assert client.post(f"{API}/shippers/{sid}/lock", headers=world["kh1"]).status_code == 403
    locked = client.post(f"{API}/shippers/{sid}/lock", headers=world["nv1"])
    assert locked.status_code == 200 and locked.json()["is_active"] is False

    bad = client.post(f"{API}/auth/login", json={"username": "ship1", "password": PASSWORD})
    assert bad.status_code == 403

    # mặc định list_shippers không hiện tài khoản đã khoá; include_locked=true mới thấy
    default_list = client.get(f"{API}/shippers", headers=world["nv1"]).json()
    assert all(r["shipper_id"] != sid for r in default_list)
    full_list = client.get(f"{API}/shippers", headers=world["nv1"], params={"include_locked": True}).json()
    # is_active đến thẳng từ cột SQLite (0/1), không qua public_user() nên không phải bool thật
    assert any(r["shipper_id"] == sid and not r["is_active"] for r in full_list)

    unlocked = client.post(f"{API}/shippers/{sid}/unlock", headers=world["nv1"])
    assert unlocked.status_code == 200 and unlocked.json()["is_active"] is True
    ok = client.post(f"{API}/auth/login", json={"username": "ship1", "password": PASSWORD})
    assert ok.status_code == 200

    assert client.post(f"{API}/shippers/99999/lock", headers=world["nv1"]).status_code == 404


def test_shipper_profile_update_and_workload(client, world):
    sid = _shipper_id(client, world, "ship1")
    upd = client.put(f"{API}/shippers/{sid}", headers=world["nv1"],
                     json={"full_name": "Ship One Moi", "vehicle_id": "BIKE_X"})
    assert upd.status_code == 200
    assert upd.json()["full_name"] == "Ship One Moi"
    assert upd.json()["shipper"]["vehicle_id"] == "BIKE_X"

    blank = client.put(f"{API}/shippers/{sid}", headers=world["nv1"], json={"vehicle_id": "   "})
    assert blank.status_code == 422

    wl = client.get(f"{API}/shippers/{sid}/workload", headers=world["nv1"])
    assert wl.status_code == 200
    body = wl.json()
    assert body["shipper_id"] == sid and body["current_route"] is None and body["route_counts"] == {}

    assert client.get(f"{API}/shippers/99999/workload", headers=world["nv1"]).status_code == 404
    assert client.put(f"{API}/shippers/{sid}", headers=world["kh1"], json={"full_name": "x"}).status_code == 403
