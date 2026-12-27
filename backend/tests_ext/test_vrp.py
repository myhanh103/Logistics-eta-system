"""VRP đa xe (P3, audit 12/2026): phân nhiều đơn cho nhiều shipper rảnh cùng lúc (sweep quanh kho)."""

API = "/ext/api"
DEPOT = {"lat": 10.7769, "lng": 106.7009}


def _confirmed_order(client, h, user, lat, lng, weight_kg=1):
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


def _shipper_id(client, h, username):
    rows = client.get(f"{API}/shippers", headers=h["nv1"]).json()
    return next(r["shipper_id"] for r in rows if r["full_name"] == username.upper())


def test_multi_vehicle_split_between_available_shippers(client, world):
    # 4 đơn quanh 4 hướng khác nhau của kho -> sweep nên chia 2 shipper, mỗi người 2 đơn liền góc.
    o_n = _confirmed_order(client, world, "kh1", lat=DEPOT["lat"] + 0.01, lng=DEPOT["lng"])
    o_e = _confirmed_order(client, world, "kh1", lat=DEPOT["lat"], lng=DEPOT["lng"] + 0.01)
    o_s = _confirmed_order(client, world, "kh2", lat=DEPOT["lat"] - 0.01, lng=DEPOT["lng"])
    o_w = _confirmed_order(client, world, "kh2", lat=DEPOT["lat"], lng=DEPOT["lng"] - 0.01)

    r = client.post(f"{API}/routes/multi-vehicle", headers=world["nv1"],
                    json={"order_ids": [o_n, o_e, o_s, o_w], "depot": DEPOT})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["created_routes"]) == 2
    assert body["failed_groups"] == []
    assert body["unassigned_order_codes"] == []

    all_stop_codes = set()
    for route in body["created_routes"]:
        detail = client.get(f"{API}/routes/{route['route_id']}", headers=world["nv1"]).json()
        for stop in detail["stops"]:
            all_stop_codes.add(stop["order_code"])
    assert len(all_stop_codes) == 4  # không đơn nào bị giao trùng hoặc bỏ sót

    # cả 2 shipper đang BUSY, không còn ai rảnh
    assert all(s["status"] == "BUSY" for s in client.get(f"{API}/shippers", headers=world["nv1"]).json())


def test_multi_vehicle_validation_and_no_available_shipper(client, world):
    o1 = _confirmed_order(client, world, "kh1", lat=DEPOT["lat"], lng=DEPOT["lng"])

    assert client.post(f"{API}/routes/multi-vehicle", headers=world["kh1"],
                       json={"order_ids": [o1], "depot": DEPOT}).status_code == 403

    dup = client.post(f"{API}/routes/multi-vehicle", headers=world["nv1"],
                      json={"order_ids": [o1, o1], "depot": DEPOT})
    assert dup.status_code == 422

    missing = client.post(f"{API}/routes/multi-vehicle", headers=world["nv1"],
                          json={"order_ids": [999999], "depot": DEPOT})
    assert missing.status_code == 404

    # Cả 2 shipper đang BUSY (đã nhận tuyến) -> không còn ai rảnh để phân VRP
    sid1 = _shipper_id(client, world, "ship1")
    sid2 = _shipper_id(client, world, "ship2")
    o_busy1 = _confirmed_order(client, world, "kh1", lat=DEPOT["lat"] + 0.02, lng=DEPOT["lng"])
    o_busy2 = _confirmed_order(client, world, "kh2", lat=DEPOT["lat"] - 0.02, lng=DEPOT["lng"])
    assert client.post(f"{API}/routes", headers=world["nv1"],
                       json={"shipper_id": sid1, "order_ids": [o_busy1], "depot": DEPOT,
                             "optimize": False}).status_code == 201
    assert client.post(f"{API}/routes", headers=world["nv1"],
                       json={"shipper_id": sid2, "order_ids": [o_busy2], "depot": DEPOT,
                             "optimize": False}).status_code == 201

    none_available = client.post(f"{API}/routes/multi-vehicle", headers=world["nv1"],
                                 json={"order_ids": [o1], "depot": DEPOT})
    assert none_available.status_code == 422
    assert "rảnh" in none_available.json()["detail"]

    # Truyền shipper_ids=[] tường minh -> không có shipper nào trong danh sách, báo lỗi tương tự
    empty_list = client.post(f"{API}/routes/multi-vehicle", headers=world["nv1"],
                             json={"order_ids": [o1], "depot": DEPOT, "shipper_ids": []})
    assert empty_list.status_code == 422


def test_multi_vehicle_explicit_shipper_ids_and_overflow_unassigned(client, world):
    sid1 = _shipper_id(client, world, "ship1")
    o1 = _confirmed_order(client, world, "kh1", lat=DEPOT["lat"] + 0.01, lng=DEPOT["lng"])
    o2 = _confirmed_order(client, world, "kh2", lat=DEPOT["lat"] - 0.01, lng=DEPOT["lng"])

    # chỉ định đúng 1 shipper cho 2 đơn: 1 tuyến được tạo, không đơn nào unassigned (gộp vào
    # cùng 1 nhóm vì chỉ có 1 shipper khả dụng trong danh sách truyền vào)
    r = client.post(f"{API}/routes/multi-vehicle", headers=world["nv1"],
                    json={"order_ids": [o1, o2], "depot": DEPOT, "shipper_ids": [sid1]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["created_routes"]) == 1
    assert body["created_routes"][0]["shipper_id"] == sid1
    assert body["unassigned_order_codes"] == []
