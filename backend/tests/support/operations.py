from datetime import datetime, timedelta, timezone

API = "/ext/api"


DEPOT = {"lat": 10.7769, "lng": 106.7009}


def iso(minutes=0):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def order(client, h, dlat=0.0, dlng=0.0, kg=1.0, qty=1, due=None, address="Quận 1", confirm=True):
    body = {"items": [{"item_name": "Hàng", "quantity": qty, "weight_kg": kg}], "delivery_address": address,
            "lat": DEPOT["lat"] + dlat, "lng": DEPOT["lng"] + dlng, **({"deadline": iso(due)} if due else {})}
    r = client.post(f"{API}/orders", headers=h["kh1"], json=body)
    assert r.status_code == 201, r.text
    if confirm:
        assert client.post(f"{API}/orders/{r.json()['order_id']}/confirm", headers=h["nv1"]).status_code == 200
    return r.json()["order_id"]


def shipper(client, h, name):
    return next(s["shipper_id"] for s in client.get(f"{API}/shippers", headers=h["nv1"]).json() if s["full_name"] == name.upper())


def start(client, h, who, ids):
    r = client.post(f"{API}/routes", headers=h["nv1"], json={"shipper_id": shipper(client, h, who), "order_ids": ids, "depot": DEPOT,
                                                            "optimize": False})
    assert r.status_code == 201, r.text
    assert client.post(f"{API}/routes/{r.json()['route_id']}/start", headers=h[who]).status_code == 200
    return r.json()["route_id"]


def route(client, h, rid):
    return client.get(f"{API}/routes/{rid}", headers=h["nv1"]).json()


def login(client, name, password):
    return client.post(f"{API}/auth/login", json={"username": name, "password": password})


def breakdown(client, h, rid, who="ship1"):
    assert client.post(f"{API}/routes/{rid}/exceptions", headers=h[who], json={"category": "VEHICLE_BREAKDOWN"}).status_code == 201


def rescue(client, h, rid):
    return client.post(f"{API}/routes/{rid}/rescue", headers=h["nv1"])


def approve(client, h, decision):
    return client.post(f"{API}/dispatch-decisions/{decision['decision_id']}/approve", headers=h["nv1"])
