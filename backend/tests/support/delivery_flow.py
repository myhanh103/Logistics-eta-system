from datetime import datetime, timedelta, timezone

API = "/ext/api"


DEPOT = {"lat": 10.7769, "lng": 106.7009}


def iso(delta_s=0):
    return (datetime.now(timezone.utc) + timedelta(seconds=delta_s)).isoformat()


def new_order(client, h, user="kh1", lat=10.7800, lng=106.7020, deadline=None, name="Hàng A"):
    body = {"items": [{"item_name": name, "quantity": 2, "weight_kg": 1.5}], "delivery_address": "Quận 1", "lat": lat, "lng": lng}
    if deadline:
        body["deadline"] = deadline
    r = client.post(f"{API}/orders", headers=h[user], json=body)
    assert r.status_code == 201, r.text
    return r.json()


def confirmed(client, h, **kw):
    o = new_order(client, h, **kw)
    r = client.post(f"{API}/orders/{o['order_id']}/confirm", headers=h["nv1"])
    assert r.status_code == 200, r.text
    return r.json()


def shipper_id(client, h, name_index=0):
    return client.get(f"{API}/shippers", headers=h["nv1"]).json()[name_index]["shipper_id"]


def make_route(client, h, orders, optimize=False, shipper=0):
    r = client.post(f"{API}/routes", headers=h["nv1"], json={
        "shipper_id": shipper_id(client, h, shipper), "order_ids": [o["order_id"] for o in orders],
        "depot": DEPOT, "optimize": optimize})
    assert r.status_code == 201, r.text
    return r.json()


def notes(client, h, user):
    return client.get(f"{API}/notifications", headers=h[user]).json()


def _two_late_later_stops(client, world):
    a = confirmed(client, world, lat=10.7790, lng=106.7020, deadline=iso(6 * 3600))
    b = confirmed(client, world, lat=10.8200, lng=106.7400, deadline=iso(120))
    c = confirmed(client, world, lat=10.8100, lng=106.7300, deadline=iso(120))
    rid = make_route(client, world, [a, b, c])["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    return rid, b, c


def _create_legacy_trip(client, world, trip_id="WS_TRIP_1"):
    r = client.post("/api/v1/trips", headers=world["nv1"], json={"trip_id": trip_id, "depot": DEPOT,
                                            "stops": [{"order_id": "W1", "lat": 10.7800, "lng": 106.7020}]})
    assert r.status_code == 201, r.text
    return trip_id


_REOPT_T = [[0, 100, 1000, 1000],
            [100, 0, 900, 100],
            [1000, 900, 0, 500],
            [1000, 100, 500, 0]]


def _fake_matrices(client, origin, geo_stops):
    return _REOPT_T, _REOPT_T


def _setup_reopt_route(client, world, monkeypatch):
    from logistics.features.delivery_routes import reopt_service
    monkeypatch.setattr(reopt_service, "matrices_from_osrm", _fake_matrices)
    a = confirmed(client, world, user="kh1", lat=10.771, lng=106.701, deadline=iso(2000), name="A")
    b = confirmed(client, world, user="kh2", lat=10.772, lng=106.702, deadline=iso(950), name="B")
    c = confirmed(client, world, user="kh1", lat=10.773, lng=106.703, deadline=iso(10_000), name="C")
    route = make_route(client, world, [a, b, c], optimize=False)
    rid = route["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    return rid, a, b, c


def _euclid_matrices(client, origin, geo_stops):
    import math
    pts = [origin] + [(g.lat, g.lon) for g in geo_stops]

    def d(a, b):
        return math.hypot(a[0] - b[0], a[1] - b[1]) * 111_000

    dist = [[d(pts[i], pts[j]) for j in range(len(pts))] for i in range(len(pts))]
    time_ = [[v / 10.0 for v in row] for row in dist]
    return time_, dist


def _trip_stop_codes(trip_id, status=None):
    from logistics.features.tracking.trip_state_service import trip_state_service
    trip = trip_state_service.get_trip(trip_id)
    return [s["order_id"] for s in trip["stops"] if status is None or s["status"] == status]


def _count_matrix_calls(monkeypatch, fails):
    from logistics.features.delivery_routes import reopt_service
    calls, real = [], reopt_service.matrices_from_osrm

    def matrix(*args):
        calls.append(1)
        if fails:
            raise reopt_service.OsrmUnavailableError("tắt")
        return real(*args)
    monkeypatch.setattr(reopt_service, "matrices_from_osrm", matrix)
    return calls


def _ping(client, world, rid, step):
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769 + step * 1e-4, "lng": 106.7009})
    assert r.status_code == 200, r.text
