import pytest
from starlette.websockets import WebSocketDisconnect

from conftest import PASSWORD
from instant_orders import API, place

V1 = "/api/v1/trips"
SAMPLE = {"trip_id": "MAU_1", "depot": {"lat": 10.7769, "lng": 106.7009}, "stops": [{"order_id": "X1", "lat": 10.78, "lng": 106.70}]}


@pytest.fixture()
def trip(client, world):
    o = place(client, world)
    route = client.get(f"{API}/routes/{o['route']['route_id']}", headers=world["nv1"]).json()
    mine = o["shipper"]["full_name"].lower()
    return route["trip_id"], world[mine], world["ship2" if mine == "ship1" else "ship1"], route


def _token(headers):
    return headers["Authorization"].split()[1]


def test_reading_trips_needs_a_login(client, trip):
    tid = trip[0]
    for url in (V1, f"{V1}/", f"{V1}/{tid}/status", f"{V1}/{tid}/replay", f"{V1}/KHONG_CO/status"):
        assert client.get(url).status_code == 401, url


def test_only_people_who_may_see_the_route_read_its_trip(client, world, trip):
    tid, mine, other, _ = trip
    for part in ("status", "replay"):
        url = f"{V1}/{tid}/{part}"
        assert client.get(url, headers=mine).status_code == 200
        assert client.get(url, headers=world["nv1"]).status_code == 200
        assert client.get(url, headers=other).status_code == 403
        assert client.get(url, headers=world["kh1"]).status_code == 403
        assert client.get(url.replace("RT-", "%52T-"), headers=other).status_code == 403


def test_trip_list_only_shows_what_the_caller_may_open(client, world, trip):
    tid, mine, other, _ = trip
    client.post(V1, json=SAMPLE, headers=world["nv1"])
    seen = lambda h: {t["trip_id"] for t in client.get(V1, headers=h).json()}  # noqa: E731
    try:
        assert {tid, "MAU_1"} <= seen(world["nv1"]) and {tid, "MAU_1"} <= seen(mine)
        for h in (other, world["kh1"]):
            assert tid not in seen(h) and "MAU_1" in seen(h)
        assert client.get(f"{V1}/MAU_1/status", headers=world["kh1"]).status_code == 200
    finally:
        from logistics.features.tracking import eta_gateway as eta_gateway
        eta_gateway.delete_trip("MAU_1")


def _ws_code(client, tid, protocols=None):
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect(f"{API}/ws/trips/{tid}", subprotocols=protocols) as ws:
            ws.receive_json()
    return e.value.code


def test_live_feed_checks_the_same_rights(client, world, trip):
    tid, mine, other, _ = trip
    assert _ws_code(client, tid) == 1008
    assert _ws_code(client, tid, ["bearer", "rac"]) == 1008
    assert _ws_code(client, tid, ["bearer", _token(other)]) == 1008
    with client.websocket_connect(f"{API}/ws/trips/{tid}", subprotocols=["bearer", _token(mine)]) as ws:
        assert ws.accepted_subprotocol == "bearer"
        assert ws.receive_json()["trip_id"] == tid


def test_live_feed_stops_when_the_account_is_locked(client, world, trip, db):
    tid, mine, _, route = trip
    with client.websocket_connect(f"{API}/ws/trips/{tid}", subprotocols=["bearer", _token(mine)]) as ws:
        ws.receive_json()
        db.execute("UPDATE users SET is_active = 0 WHERE user_id = ?", (route["shipper_user_id"],))
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_temporary_password_cannot_read_trips(client, world, trip):
    uid = client.get(f"{API}/auth/me", headers=world["kh1"]).json()["user_id"]
    temp = client.post(f"{API}/users/{uid}/reset-password", headers=world["admin"]).json()["temporary_password"]
    assert temp != PASSWORD
    token = client.post(f"{API}/auth/login", json={"username": "kh1", "password": temp}).json()["token"]
    assert client.get(V1, headers={"Authorization": f"Bearer {token}"}).status_code == 403
