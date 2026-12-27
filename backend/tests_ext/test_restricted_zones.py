""""Chọn tuyến theo biển báo" (audit 12/2026): khu vực cấm/giới hạn theo loại xe.

Không build lại OSRM với profile xe tải riêng (cần Docker + dữ liệu bản đồ, không kiểm thử được
ở môi trường CI/dev) -> dùng khu vực tự khai (mô phỏng biển báo cấm tải thực tế), kiểm tra bằng
khoảng cách Haversine, chặn tạo tuyến nếu điểm giao/kho nằm trong vùng cấm với loại xe tương ứng."""

from conftest import PASSWORD

API = "/ext/api"
DEPOT = {"lat": 10.7769, "lng": 106.7009}
ZONE_CENTER = {"lat": 10.7800, "lng": 106.7020}  # trùng điểm giao mặc định của _confirmed_order


def _shipper_id(client, h, username="ship1"):
    rows = client.get(f"{API}/shippers", headers=h["nv1"]).json()
    return next(r["shipper_id"] for r in rows if r["full_name"] == username.upper())


def _confirmed_order(client, h, user="kh1", lat=10.7800, lng=106.7020, weight_kg=1):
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


def _assign_vehicle(client, h, shipper_id, vehicle_type, plate):
    v = client.post(f"{API}/vehicles", headers=h["nv1"],
                    json={"plate_number": plate, "vehicle_type": vehicle_type}).json()
    client.post(f"{API}/vehicles/{v['vehicle_id']}/assign", headers=h["nv1"], json={"shipper_id": shipper_id})
    return v


def test_zone_crud_validation_and_role_guard(client, world):
    assert client.post(f"{API}/restricted-zones", headers=world["kh1"],
                       json={"name": "x", "vehicle_types": ["TRUCK"], "center_lat": 10.78,
                             "center_lng": 106.70, "radius_m": 500}).status_code == 403

    bad_type = client.post(f"{API}/restricted-zones", headers=world["nv1"],
                           json={"name": "x", "vehicle_types": ["JET"], "center_lat": 10.78,
                                 "center_lng": 106.70, "radius_m": 500})
    assert bad_type.status_code == 422

    r = client.post(f"{API}/restricted-zones", headers=world["nv1"],
                    json={"name": "Khu cấm tải Q1", "vehicle_types": ["TRUCK"], "center_lat": 10.78,
                          "center_lng": 106.70, "radius_m": 500, "note": "biển cấm tải giờ cao điểm"})
    assert r.status_code == 201, r.text
    zone = r.json()
    assert zone["vehicle_types"] == ["TRUCK"]

    lst = client.get(f"{API}/restricted-zones", headers=world["nv1"]).json()
    assert any(z["zone_id"] == zone["zone_id"] for z in lst)

    got = client.get(f"{API}/restricted-zones/{zone['zone_id']}", headers=world["nv1"])
    assert got.status_code == 200
    assert client.get(f"{API}/restricted-zones/99999", headers=world["nv1"]).status_code == 404

    upd = client.put(f"{API}/restricted-zones/{zone['zone_id']}", headers=world["nv1"],
                     json={"vehicle_types": ["TRUCK", "VAN"], "radius_m": 800})
    assert upd.status_code == 200
    assert sorted(upd.json()["vehicle_types"]) == ["TRUCK", "VAN"]
    assert upd.json()["radius_m"] == 800

    assert client.delete(f"{API}/restricted-zones/{zone['zone_id']}", headers=world["kh1"]).status_code == 403
    assert client.delete(f"{API}/restricted-zones/{zone['zone_id']}", headers=world["nv1"]).status_code == 204
    assert client.get(f"{API}/restricted-zones/{zone['zone_id']}", headers=world["nv1"]).status_code == 404


def test_route_creation_blocked_for_restricted_vehicle_type(client, world):
    client.post(f"{API}/restricted-zones", headers=world["nv1"],
               json={"name": "Khu cấm xe tải", "vehicle_types": ["TRUCK"],
                     "center_lat": ZONE_CENTER["lat"], "center_lng": ZONE_CENTER["lng"], "radius_m": 500})

    sid = _shipper_id(client, world, "ship1")
    _assign_vehicle(client, world, sid, "TRUCK", "ZONE-TRUCK-1")
    oid = _confirmed_order(client, world, lat=ZONE_CENTER["lat"], lng=ZONE_CENTER["lng"])

    blocked = client.post(f"{API}/routes", headers=world["nv1"], json={
        "shipper_id": sid, "order_ids": [oid], "depot": DEPOT, "optimize": False})
    assert blocked.status_code == 422
    assert "khu vực cấm" in blocked.json()["detail"]
    # đơn không bị ASSIGNED oan khi route bị chặn
    assert client.get(f"{API}/orders/{oid}", headers=world["nv1"]).json()["status"] == "CONFIRMED"


def test_route_creation_allowed_for_other_vehicle_type_or_outside_zone_or_no_vehicle(client, world):
    client.post(f"{API}/restricted-zones", headers=world["nv1"],
               json={"name": "Khu cấm xe tải", "vehicle_types": ["TRUCK"],
                     "center_lat": ZONE_CENTER["lat"], "center_lng": ZONE_CENTER["lng"], "radius_m": 500})

    # Xe máy (không thuộc danh sách bị cấm) -> vào vùng vẫn được
    sid1 = _shipper_id(client, world, "ship1")
    _assign_vehicle(client, world, sid1, "MOTORBIKE", "ZONE-MOTO-1")
    oid1 = _confirmed_order(client, world, user="kh1", lat=ZONE_CENTER["lat"], lng=ZONE_CENTER["lng"])
    ok_other_type = client.post(f"{API}/routes", headers=world["nv1"], json={
        "shipper_id": sid1, "order_ids": [oid1], "depot": DEPOT, "optimize": False})
    assert ok_other_type.status_code == 201, ok_other_type.text

    sid2 = _shipper_id(client, world, "ship2")

    # Xe tải nhưng kho + điểm giao đều ở xa (ngoài bán kính 500m) -> được
    _assign_vehicle(client, world, sid2, "TRUCK", "ZONE-TRUCK-2")
    oid2 = _confirmed_order(client, world, user="kh2", lat=10.90, lng=106.90)
    far_depot = {"lat": 10.90, "lng": 106.89}
    ok_outside = client.post(f"{API}/routes", headers=world["nv1"], json={
        "shipper_id": sid2, "order_ids": [oid2], "depot": far_depot, "optimize": False})
    assert ok_outside.status_code == 201, ok_outside.text

    # Shipper chưa gán xe -> không biết loại xe, không đủ dữ liệu để kiểm tra, không chặn dù vào vùng
    assert client.post(f"{API}/users", headers=world["admin"],
                       json={"username": "ship3", "password": PASSWORD, "role": "shipper",
                             "full_name": "SHIP3", "vehicle_id": "TRUCK_C"}).status_code == 201
    assert client.post(f"{API}/auth/register", json={"username": "kh3", "password": PASSWORD,
                                                      "full_name": "KH3"}).status_code == 201
    sid3 = _shipper_id(client, world, "ship3")
    h3 = client.post(f"{API}/auth/login", json={"username": "kh3", "password": PASSWORD})
    world3 = {"kh3": {"Authorization": f"Bearer {h3.json()['token']}"}, "nv1": world["nv1"]}
    oid3 = _confirmed_order(client, world3, user="kh3", lat=ZONE_CENTER["lat"], lng=ZONE_CENTER["lng"])
    ok_no_vehicle = client.post(f"{API}/routes", headers=world["nv1"], json={
        "shipper_id": sid3, "order_ids": [oid3], "depot": DEPOT, "optimize": False})
    assert ok_no_vehicle.status_code == 201, ok_no_vehicle.text
