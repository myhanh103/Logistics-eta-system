API = "/ext/api"


PICK = {"lat": 10.7769, "lng": 106.7009}


DROP = {"lat": 10.7869, "lng": 106.6959}


def place(client, h, who="kh1", kg=1.0, **extra):
    r = client.post(f"{API}/orders", headers=h[who], json={
        "items": [{"item_name": "Hàng", "quantity": 1, "weight_kg": kg}], "pickup_address": "Chợ Bến Thành", "pickup_lat": PICK["lat"],
        "pickup_lng": PICK["lng"], "delivery_address": "Quận 3", **DROP, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def online(client, h, who, dlat):
    r = client.post(f"{API}/shippers/me/location", headers=h[who], json={"lat": PICK["lat"] + dlat, "lng": PICK["lng"]})
    assert r.status_code == 200, r.text


def notes(client, h, who):
    return client.get(f"{API}/notifications", headers=h[who]).json()


def ids(client, h):
    return {s["full_name"]: s["shipper_id"] for s in client.get(f"{API}/shippers", headers=h["nv1"]).json()}


LINE = {"type": "LineString", "coordinates": [[PICK["lng"], PICK["lat"]], [106.70, 10.78], [DROP["lng"], DROP["lat"]]]}
