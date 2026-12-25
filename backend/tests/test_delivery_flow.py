from datetime import datetime, timedelta, timezone

import pytest

from conftest import PASSWORD, _login, give_vehicle
from delivery_flow import API, DEPOT, iso, new_order, confirmed, shipper_id, make_route, notes, _two_late_later_stops, _create_legacy_trip, _fake_matrices, _setup_reopt_route, _euclid_matrices, _trip_stop_codes, _count_matrix_calls, _ping


def test_password_and_token_primitives():
    from logistics.core import security
    stored = security.hash_password("abcdefgh")
    assert security.verify_password("abcdefgh", stored) and not security.verify_password("abcdefgx", stored)
    assert "abcdefgh" not in stored
    tok = security.create_token(7, "manager")
    assert security.decode_token(tok)["uid"] == 7
    assert security.decode_token(tok[:-2] + "xx") is None
    assert security.decode_token(security.create_token(7, "manager", ttl_s=-5)) is None
    assert security.decode_token("rác") is None


def test_register_login_and_validation(client, world):
    assert client.post(f"{API}/auth/register", json={"username": "kh1", "password": PASSWORD, "full_name": "x"}).status_code == 409
    assert client.post(f"{API}/auth/register", json={"username": "kh9", "password": "ngan", "full_name": "x"}).status_code == 422
    assert client.post(f"{API}/auth/register", json={"username": "Kh 9!", "password": PASSWORD, "full_name": "x"}).status_code == 422
    bad1 = client.post(f"{API}/auth/login", json={"username": "kh1", "password": "sai-mat-khau"})
    bad2 = client.post(f"{API}/auth/login", json={"username": "khong-co", "password": "sai-mat-khau"})
    assert bad1.status_code == bad2.status_code == 401 and bad1.json() == bad2.json()
    me = client.get(f"{API}/auth/me", headers=world["kh1"]).json()
    assert me["role"] == "customer" and "password_hash" not in me


def test_auth_required_and_role_guard(client, world):
    assert client.get(f"{API}/orders").status_code == 401
    assert client.get(f"{API}/orders", headers={"Authorization": "Bearer abc.def"}).status_code == 401
    assert client.get(f"{API}/alerts", headers=world["kh1"]).status_code == 403
    assert client.post(f"{API}/users", headers=world["nv1"], json={"username": "zzz", "password": PASSWORD, "role": "manager", "full_name": "z"}).status_code == 403
    r = client.post(f"{API}/auth/register", json={"username": "hack", "password": PASSWORD, "full_name": "h", "role": "admin"})
    assert r.status_code == 201 and r.json()["role"] == "customer"
    r = client.post(f"{API}/users", headers=world["admin"], json={"username": "ship9", "password": PASSWORD, "role": "shipper", "full_name": "s"})
    assert r.status_code == 422


def test_manager_role_access(client, world):
    assert client.post(f"{API}/users", headers=world["admin"], json={
        "username": "nvcu", "password": PASSWORD, "role": "staff", "full_name": "x"}).status_code == 422
    r = client.post(f"{API}/users", headers=world["admin"],
                    json={"username": "qlgs1", "password": PASSWORD, "role": "manager", "full_name": "QL Giao Sếp"})
    assert r.status_code == 201 and r.json()["role"] == "manager"
    r = client.post(f"{API}/auth/change-password", headers=_login(client, "qlgs1"),
                    json={"current_password": PASSWORD, "new_password": "tu-dat-lai-1"})
    mgr = {"Authorization": f"Bearer {r.json()['token']}"}

    r2 = client.post(f"{API}/auth/register", json={"username": "hack2", "password": PASSWORD, "full_name": "h", "role": "manager"})
    assert r2.status_code == 201 and r2.json()["role"] == "customer"

    assert client.get(f"{API}/customers", headers=mgr).status_code == 200
    assert client.get(f"{API}/shippers", headers=mgr).status_code == 200
    assert client.get(f"{API}/shippers/pending", headers=mgr).status_code == 200

    r3 = client.post(f"{API}/users", headers=mgr, json={"username": "zzz2", "password": PASSWORD, "role": "manager", "full_name": "z"})
    assert r3.status_code == 403


def test_locked_user_cannot_use_old_token(client, world, db):
    db.execute("UPDATE users SET is_active = 0 WHERE username = 'kh1'")
    assert client.get(f"{API}/auth/me", headers=world["kh1"]).status_code == 401


def test_customer_self_register_is_active_immediately(client, world):
    r = client.post(f"{API}/auth/register", json={"username": "kh3", "password": PASSWORD, "full_name": "KH3"})
    assert r.status_code == 201 and r.json()["role"] == "customer" and r.json()["is_active"] is True
    assert client.post(f"{API}/auth/login", json={"username": "kh3", "password": PASSWORD}).status_code == 200


def test_shipper_self_register_requires_staff_approval(client, world):
    r = client.post(f"{API}/auth/register", json={
        "username": "ship9", "password": PASSWORD, "full_name": "Ship9", "role": "shipper", "vehicle_id": "TRUCK_X",
    })
    assert r.status_code == 201 and r.json()["role"] == "shipper" and r.json()["is_active"] is False

    bad = client.post(f"{API}/auth/login", json={"username": "ship9", "password": PASSWORD})
    assert bad.status_code == 403

    assert client.get(f"{API}/shippers/pending", headers=world["kh1"]).status_code == 403

    pending = client.get(f"{API}/shippers/pending", headers=world["nv1"]).json()
    assert any(u["username"] == "ship9" for u in pending)
    shipper_id = next(u["shipper"]["shipper_id"] for u in pending if u["username"] == "ship9")

    approved = client.post(f"{API}/shippers/{shipper_id}/approve", headers=world["nv1"])
    assert approved.status_code == 200 and approved.json()["is_active"] is True

    assert client.post(f"{API}/auth/login", json={"username": "ship9", "password": PASSWORD}).status_code == 200
    pending_after = client.get(f"{API}/shippers/pending", headers=world["nv1"]).json()
    assert not any(u["username"] == "ship9" for u in pending_after)


def test_shipper_self_register_without_vehicle_id_rejected(client, world):
    r = client.post(f"{API}/auth/register", json={
        "username": "ship-no-xe", "password": PASSWORD, "full_name": "X", "role": "shipper",
    })
    assert r.status_code == 422


def test_reject_pending_shipper_deletes_account(client, world):
    client.post(f"{API}/auth/register", json={
        "username": "ship-tu-choi", "password": PASSWORD, "full_name": "X", "role": "shipper", "vehicle_id": "TRUCK_Z",
    })
    pending = client.get(f"{API}/shippers/pending", headers=world["nv1"]).json()
    shipper_id = next(u["shipper"]["shipper_id"] for u in pending if u["username"] == "ship-tu-choi")

    assert client.post(f"{API}/shippers/{shipper_id}/reject", headers=world["nv1"]).status_code == 204
    again = client.post(f"{API}/auth/register", json={
        "username": "ship-tu-choi", "password": PASSWORD, "full_name": "X", "role": "shipper", "vehicle_id": "TRUCK_Z",
    })
    assert again.status_code == 201


def test_approve_or_reject_unknown_pending_shipper_404(client, world):
    assert client.post(f"{API}/shippers/999999/approve", headers=world["nv1"]).status_code == 404
    assert client.post(f"{API}/shippers/999999/reject", headers=world["nv1"]).status_code == 404
    active_shipper_id = client.get(f"{API}/auth/me", headers=world["ship1"]).json()["shipper"]["shipper_id"]
    assert client.post(f"{API}/shippers/{active_shipper_id}/approve", headers=world["nv1"]).status_code == 404


def test_order_validation(client, world):
    h = world["kh1"]
    assert client.post(f"{API}/orders", headers=h, json={"items": [], "lat": 10, "lng": 106, "delivery_address": "a"}).status_code == 422
    assert client.post(f"{API}/orders", headers=h, json={"items": [{"item_name": "a"}]}).status_code == 422
    assert client.post(f"{API}/orders", headers=h, json={"items": [{"item_name": "a"}], "lat": 999, "lng": 106, "delivery_address": "a"}).status_code == 422
    assert client.post(f"{API}/orders", headers=h, json={"items": [{"item_name": "a", "quantity": 0}], "lat": 10, "lng": 106, "delivery_address": "a"}).status_code == 422
    assert client.post(f"{API}/orders", headers=h, json={"items": [{"item_name": "a"}], "lat": 10, "lng": 106, "delivery_address": "a", "deadline": iso(-3600)}).status_code == 422
    assert client.post(f"{API}/orders", headers=h, json={"items": [{"item_name": "a"}], "lat": 10, "lng": 106, "delivery_address": "a", "deadline": "không phải ngày"}).status_code == 422
    assert client.post(f"{API}/orders", headers=world["nv1"], json={"items": [{"item_name": "a"}], "lat": 10, "lng": 106, "delivery_address": "a"}).status_code == 403


def test_default_address_from_profile(client, world):
    r = client.put(f"{API}/customers/me", headers=world["kh1"], json={"address": "12 Lê Lợi", "lat": 10.77, "lng": 106.70})
    assert r.status_code == 200 and r.json()["customer"]["address"] == "12 Lê Lợi"
    r = client.post(f"{API}/orders", headers=world["kh1"], json={"items": [{"item_name": "Sách"}]})
    assert r.status_code == 201 and r.json()["delivery_address"] == "12 Lê Lợi"


def test_order_visibility_and_lifecycle(client, world):
    o = new_order(client, world)
    oid = o["order_id"]
    assert o["status"] == "NEW" and o["order_code"] == f"ORD{oid:06d}" and o["items"][0]["quantity"] == 2
    assert client.get(f"{API}/orders/{oid}", headers=world["kh2"]).status_code == 403
    assert client.get(f"{API}/orders", headers=world["kh2"]).json() == []
    assert len(client.get(f"{API}/orders", headers=world["nv1"]).json()) == 1
    assert client.post(f"{API}/orders/{oid}/confirm", headers=world["kh1"]).status_code == 403
    assert client.post(f"{API}/orders/{oid}/confirm", headers=world["nv1"]).status_code == 200
    assert client.post(f"{API}/orders/{oid}/confirm", headers=world["nv1"]).status_code == 409
    assert client.put(f"{API}/orders/{oid}", headers=world["kh1"], json={"note": "x"}).status_code == 409
    assert client.put(f"{API}/orders/{oid}", headers=world["nv1"], json={"note": "gọi trước"}).json()["note"] == "gọi trước"
    got = client.get(f"{API}/orders/{oid}", headers=world["kh1"]).json()
    assert [p["status"] for p in got["progress"]] == ["NEW", "CONFIRMED"]
    assert client.get(f"{API}/orders?status=NEW", headers=world["nv1"]).json() == []
    assert client.get(f"{API}/orders?status=XXX", headers=world["nv1"]).status_code == 422


def test_cancel_rules(client, world):
    o = new_order(client, world)
    assert client.post(f"{API}/orders/{o['order_id']}/cancel", headers=world["kh2"], json={}).status_code == 403
    r = client.post(f"{API}/orders/{o['order_id']}/cancel", headers=world["kh1"], json={"reason": "đổi ý"})
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    assert client.post(f"{API}/orders/{o['order_id']}/cancel", headers=world["kh1"], json={}).status_code == 409
    assert client.post(f"{API}/orders/{o['order_id']}/confirm", headers=world["nv1"]).status_code == 409


def test_notification_recipients_for_confirm_and_staff_cancel(client, world):
    o = new_order(client, world)
    client.post(f"{API}/orders/{o['order_id']}/confirm", headers=world["nv1"])
    assert [n["type"] for n in notes(client, world, "kh1")] == ["ORDER_CONFIRMED"]
    assert [n["type"] for n in notes(client, world, "nv1")] == ["NEW_ORDER"]
    assert notes(client, world, "kh2") == []
    client.post(f"{API}/orders/{o['order_id']}/cancel", headers=world["nv1"], json={"reason": "hết hàng"})
    assert "hết hàng" in notes(client, world, "kh1")[0]["message"]


def test_notifications_read(client, world):
    o = new_order(client, world)
    client.post(f"{API}/orders/{o['order_id']}/confirm", headers=world["nv1"])
    n = notes(client, world, "kh1")[0]
    assert client.post(f"{API}/notifications/{n['notification_id']}/read", headers=world["kh2"]).status_code == 404
    assert client.post(f"{API}/notifications/{n['notification_id']}/read", headers=world["kh1"]).json() == {"updated": 1}
    assert client.get(f"{API}/notifications?unread_only=true", headers=world["kh1"]).json() == []
    assert client.post(f"{API}/notifications/read-all", headers=world["kh1"]).json() == {"updated": 0}


def test_route_creation_rules(client, world, monkeypatch):
    o_new = new_order(client, world)
    r = client.post(f"{API}/routes", headers=world["nv1"], json={"shipper_id": shipper_id(client, world), "order_ids": [o_new["order_id"]], "depot": DEPOT})
    assert r.status_code == 409
    a, b = confirmed(client, world), confirmed(client, world, user="kh2", lat=10.79, lng=106.71)
    body = {"shipper_id": shipper_id(client, world), "depot": DEPOT}
    assert client.post(f"{API}/routes", headers=world["nv1"], json={**body, "order_ids": [a["order_id"], a["order_id"]]}).status_code == 422
    assert client.post(f"{API}/routes", headers=world["nv1"], json={**body, "order_ids": []}).status_code == 422
    assert client.post(f"{API}/routes", headers=world["nv1"], json={**body, "order_ids": [99999]}).status_code == 404
    assert client.post(f"{API}/routes", headers=world["nv1"], json={**body, "shipper_id": 999, "order_ids": [a["order_id"]]}).status_code == 404
    assert client.post(f"{API}/routes", headers=world["kh1"], json={**body, "order_ids": [a["order_id"]]}).status_code == 403
    monkeypatch.setenv("MAX_STOPS_PER_TRIP", "1")
    assert client.post(f"{API}/routes", headers=world["nv1"], json={**body, "order_ids": [a["order_id"], b["order_id"]]}).status_code == 422
    monkeypatch.delenv("MAX_STOPS_PER_TRIP")
    route = make_route(client, world, [a, b], optimize=True)
    assert sorted(s["order_code"] for s in route["stops"]) == sorted([a["order_code"], b["order_code"]])
    assert [s["seq"] for s in route["stops"]] == [1, 2]
    assert client.get(f"{API}/orders/{a['order_id']}", headers=world["kh1"]).json()["status"] == "ASSIGNED"
    assert [n["type"] for n in notes(client, world, "ship1")] == ["ASSIGNMENT"]
    c = confirmed(client, world)
    assert client.post(f"{API}/routes", headers=world["nv1"], json={**body, "order_ids": [c["order_id"]]}).status_code == 409
    assert client.post(f"{API}/routes", headers=world["nv1"], json={**body, "shipper_id": shipper_id(client, world, 1), "order_ids": [a["order_id"]]}).status_code == 409
    trip = client.get(f"/api/v1/trips/{route['trip_id']}/status", headers=world["nv1"]).json()
    assert trip["status"] == "PLANNED" and len(trip["stops"]) == 2


def test_route_creation_without_optimize_keeps_input_order(client, world):
    a = confirmed(client, world, lat=10.80, lng=106.72)
    b = confirmed(client, world, lat=10.78, lng=106.70)
    route = make_route(client, world, [a, b], optimize=False)
    assert [s["order_id"] for s in route["stops"]] == [a["order_id"], b["order_id"]] and route["optimized"] == 0


def test_full_delivery_flow(client, world):
    a = confirmed(client, world, lat=10.7790, lng=106.7020)
    b = confirmed(client, world, user="kh2", lat=10.7830, lng=106.7050)
    route = make_route(client, world, [a, b])
    rid = route["route_id"]

    assert client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009}).status_code == 409
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship2"]).status_code == 403
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 409
    assert client.get(f"{API}/orders/{a['order_id']}", headers=world["kh1"]).json()["status"] == "IN_DELIVERY"
    assert "đang được giao" in notes(client, world, "kh1")[0]["title"].lower()

    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7790, "lng": 106.7020, "speed_kmh": 30, "timestamp": iso(-60)})
    assert r.status_code == 200, r.text
    assert r.json()["arrived_stops"] == [a["order_code"]] and r.json()["next_stop"] == a["order_code"]
    assert client.get(f"{API}/orders/{a['order_id']}", headers=world["kh1"]).json()["status"] == "IN_DELIVERY"
    assert client.post(f"{API}/routes/{rid}/orders/{a['order_id']}/deliver", headers=world["ship1"]).status_code == 200
    assert client.get(f"{API}/orders/{a['order_id']}", headers=world["kh1"]).json()["status"] == "DELIVERED"
    assert any(n["title"] == "Giao hàng thành công" for n in notes(client, world, "kh1"))
    assert client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7790, "lng": 106.7020, "timestamp": iso(-120)}).status_code == 422
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7830, "lng": 106.7050, "timestamp": iso(-30)})
    assert r.status_code == 200 and r.json()["next_stop"] == b["order_code"]
    assert client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["status"] == "IN_PROGRESS"
    assert client.post(f"{API}/routes/{rid}/orders/{b['order_id']}/deliver", headers=world["ship1"]).status_code == 200
    assert client.get(f"{API}/orders/{b['order_id']}", headers=world["kh2"]).json()["status"] == "DELIVERED"
    done = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()
    assert done["status"] == "COMPLETED" and done["completed_at"]
    assert client.get(f"{API}/shippers", headers=world["nv1"]).json()[0]["status"] == "AVAILABLE"

    from logistics.core.db import get_db
    db = get_db()
    assert db.one("SELECT COUNT(*) AS n FROM gps_locations")["n"] == 2
    assert db.one("SELECT COUNT(*) AS n FROM eta_logs")["n"] == 2
    assert client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.8, "lng": 106.7}).status_code == 409
    c = confirmed(client, world)
    make_route(client, world, [c])


def test_gps_validation_and_ownership(client, world):
    a = confirmed(client, world)
    rid = make_route(client, world, [a])["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    g = lambda body, who="ship1": client.post(f"{API}/routes/{rid}/gps", headers=world[who], json=body)  # noqa: E731
    assert g({"lat": 999, "lng": 106}).status_code == 422
    assert g({"lat": 10, "lng": 106, "speed_kmh": 500}).status_code == 422
    assert g({"lat": 10.7769, "lng": 106.7009, "timestamp": iso(7200)}).status_code == 422
    assert g({"lat": 10.7769, "lng": 106.7009, "timestamp": "không phải ngày"}).status_code == 422
    assert g({"lat": 10.7769, "lng": 106.7009}, who="ship2").status_code == 403
    assert g({"lat": 10.7769, "lng": 106.7009}, who="kh1").status_code == 403
    assert g({"lat": 10.7769, "lng": 106.7009}, who="nv1").status_code == 403
    assert client.get(f"{API}/routes/{rid}", headers=world["ship2"]).status_code == 403
    assert client.get(f"{API}/routes", headers=world["ship2"]).json() == []


def test_delay_alert_lifecycle_and_notification_dedupe(client, world):
    a = confirmed(client, world, lat=10.8200, lng=106.7400, deadline=iso(60))
    rid = make_route(client, world, [a])["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009, "speed_kmh": 30, "timestamp": iso(-400)})
    assert r.status_code == 200 and r.json()["delay_risk"] == "late"
    alerts = client.get(f"{API}/alerts", headers=world["nv1"]).json()
    assert len(alerts) == 1 and alerts[0]["level"] == "late" and alerts[0]["status"] == "OPEN" and alerts[0]["slack_min"] < 0
    staff_notes = [n for n in notes(client, world, "nv1") if n["type"] == "DELAY_ALERT"]
    assert len(staff_notes) == 1 and a["order_code"] in staff_notes[0]["message"]
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7775, "lng": 106.7015, "speed_kmh": 30, "timestamp": iso(-390)})
    assert len(client.get(f"{API}/alerts", headers=world["nv1"]).json()) == 1
    assert len([n for n in notes(client, world, "nv1") if n["type"] == "DELAY_ALERT"]) == 1
    assert not [n for n in notes(client, world, "kh1") if n["type"] == "DELAY_ALERT"]
    assert not [n for n in notes(client, world, "ship1") if n["type"] == "DELAY_ALERT"]
    assert client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["open_alerts"][0]["level"] == "late"
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.8200, "lng": 106.7400, "timestamp": iso(-2)})
    client.post(f"{API}/routes/{rid}/orders/{a['order_id']}/deliver", headers=world["ship1"])
    assert client.get(f"{API}/alerts", headers=world["nv1"]).json() == []
    assert client.get(f"{API}/alerts?only_open=false", headers=world["nv1"]).json()[0]["status"] == "RESOLVED"


def test_delay_alert_for_later_stop_when_next_stop_on_time(client, world):
    a = confirmed(client, world, lat=10.7790, lng=106.7020, deadline=iso(6 * 3600))
    b = confirmed(client, world, lat=10.8200, lng=106.7400, deadline=iso(120))
    rid = make_route(client, world, [a, b])["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009, "speed_kmh": 30, "timestamp": iso(-5)})
    assert r.json()["delay_risk"] == "on_time"
    alerts = client.get(f"{API}/alerts", headers=world["nv1"]).json()
    assert [(x["order_id"], x["level"]) for x in alerts] == [(b["order_id"], "late")]
    assert alerts[0]["deadline"] == b["deadline"] and alerts[0]["slack_min"] < 0
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7771, "lng": 106.7011, "speed_kmh": 30, "timestamp": iso(-3)})
    assert len(client.get(f"{API}/alerts", headers=world["nv1"]).json()) == 1
    assert len([n for n in notes(client, world, "nv1") if n["type"] == "DELAY_ALERT"]) == 1


def test_many_later_stop_alerts_send_one_summary_notification(client, world):
    rid, b, c = _two_late_later_stops(client, world)
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009, "speed_kmh": 30, "timestamp": iso(-5)})
    assert len(client.get(f"{API}/alerts", headers=world["nv1"]).json()) == 2
    msgs = [n for n in notes(client, world, "nv1") if n["type"] == "DELAY_ALERT"]
    assert len(msgs) == 1 and b["order_code"] in msgs[0]["message"] and c["order_code"] in msgs[0]["message"]


@pytest.mark.parametrize("mode", ["not_upcoming", "no_eta"])
def test_later_stop_alert_resolves_when_no_longer_upcoming_or_no_eta(client, world, monkeypatch, mode):
    from logistics.features.tracking import eta_gateway as legacy
    from logistics.core.db import get_db
    from logistics.features.delivery_routes.routes_service import get_route
    from logistics.features.tracking import service as tracking
    rid, b, c = _two_late_later_stops(client, world)
    ts = iso(-5)
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009, "speed_kmh": 30, "timestamp": ts})
    assert {b["order_id"], c["order_id"]} <= {x["order_id"] for x in client.get(f"{API}/alerts", headers=world["nv1"]).json()}
    db = get_db()
    route = get_route(db, rid)
    trip = legacy.get_trip(route["trip_id"])
    if mode == "not_upcoming":
        monkeypatch.setattr(tracking, "upcoming_stops", lambda r, t=None: [x for x in r["stops"] if x["order_id"] == c["order_id"]])
        gone = b["order_id"]
    else:
        trip = {**trip, "stop_etas": [e for e in trip["stop_etas"] if e["order_id"] != c["order_code"]]}
        monkeypatch.setattr(tracking.legacy, "get_trip", lambda _id: trip)
        gone = c["order_id"]
    with db.tx():
        tracking._update_later_stop_alerts(db, route, route["stops"][0]["order_code"], ts)
    assert gone not in {x["order_id"] for x in client.get(f"{API}/alerts", headers=world["nv1"]).json()}


def test_single_done_definition():
    from logistics.features.delivery_routes.routes_service import is_stop_done
    assert [is_stop_done({"status": st}) for st in ("PENDING", "COMPLETED", "FAILED")] == [False, True, True]


def test_alert_notifies_only_on_first_open_or_escalation(client, world):
    from logistics.core.db import get_db
    from logistics.features.tracking.alerts_service import update_alert
    a = confirmed(client, world, deadline=iso(3600))
    rid = make_route(client, world, [a])["route_id"]
    db, order = get_db(), {"order_id": a["order_id"], "deadline": a["deadline"]}
    count = lambda: len([n for n in notes(client, world, "nv1") if n["type"] == "DELAY_ALERT"])
    seq = ["at_risk", "on_time", "at_risk", "late", "at_risk", "late", "on_time"]
    expected = [1, 1, 1, 2, 2, 2, 2]
    for level, want in zip(seq, expected):
        with db.tx():
            update_alert(db, rid, order, 10.0, iso(), level)
        assert count() == want, (level, want)


def test_single_at_risk_buffer_shared_by_all_places():
    from logistics.features.tracking import eta_gateway as legacy
    from logistics.features.delivery_routes import reopt_service
    assert reopt_service.ALERT_CFG.at_risk_buffer_s == legacy.AT_RISK_BUFFER_MIN * 60
    now = datetime.now(timezone.utc)
    assert legacy.delay_risk(10, now, (now + timedelta(minutes=14)).isoformat()) == "at_risk"
    assert legacy.delay_risk(10, now, (now + timedelta(minutes=16)).isoformat()) == "on_time"


def test_no_alert_when_on_time(client, world):
    a = confirmed(client, world, lat=10.7790, lng=106.7020, deadline=iso(6 * 3600))
    rid = make_route(client, world, [a])["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009, "speed_kmh": 30, "timestamp": iso(-10)})
    assert r.json()["delay_risk"] == "on_time"
    assert client.get(f"{API}/alerts", headers=world["nv1"]).json() == []


def test_monitor_shows_live_eta(client, world):
    a = confirmed(client, world, lat=10.8200, lng=106.7400)
    rid = make_route(client, world, [a])["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009, "timestamp": iso(-5)})
    m = client.get(f"{API}/monitor", headers=world["nv1"]).json()
    assert len(m) == 1 and m[0]["live"]["current_eta_min"] > 0 and m[0]["live"]["status"] == "IN_TRANSIT"
    live, pending = m[0]["live"], [s["order_code"] for s in m[0]["stops"] if s["status"] == "PENDING"]
    assert [e["order_id"] for e in live["stop_etas"]] == pending
    assert live["stop_etas"][0]["eta_min"] == live["current_eta_min"] and live["remaining_total_distance_km"] > 0
    assert live["remaining_geometry"]["type"] == "LineString"
    assert client.get(f"{API}/monitor", headers=world["kh1"]).status_code == 403


def test_plan_change_invalidates_per_stop_eta_until_next_gps(client, world):
    a = confirmed(client, world, lat=10.7800, lng=106.7020)
    b = confirmed(client, world, lat=10.7900, lng=106.7000)
    rid = make_route(client, world, [a, b])["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009, "timestamp": iso(-20)})
    live = client.get(f"{API}/monitor", headers=world["nv1"]).json()[0]["live"]
    assert len(live["stop_etas"]) == 2 and not live["eta_stale"]
    r = client.post(f"{API}/routes/{rid}/orders/{a['order_id']}/fail", headers=world["ship1"], json={"reason": "Khách vắng"})
    assert r.status_code == 200, r.text
    live = client.get(f"{API}/monitor", headers=world["nv1"]).json()[0]["live"]
    assert live["eta_stale"] and live["stop_etas"] is None and live["remaining_geometry"] is None
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7770, "lng": 106.7010, "timestamp": iso(-5)})
    live = client.get(f"{API}/monitor", headers=world["nv1"]).json()[0]["live"]
    assert not live["eta_stale"] and [e["order_id"] for e in live["stop_etas"]] == [b["order_code"]]


def test_monitor_includes_gps_trail_for_fleet_map(client, world):
    a = confirmed(client, world, lat=10.8200, lng=106.7400)
    rid = make_route(client, world, [a])["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009, "timestamp": iso(-20)})
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7780, "lng": 106.7030, "timestamp": iso(-10)})
    m = client.get(f"{API}/monitor", headers=world["nv1"]).json()
    trail = m[0]["live"]["trail"]
    assert len(trail) == 2
    assert trail[0]["lat"] == 10.7769 and trail[1]["lat"] == 10.7780
    single = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()
    assert "trail" not in single.get("live", {})


def test_failed_delivery_notifies_staff_and_customer(client, world):
    a = confirmed(client, world, lat=10.7790, lng=106.7020)
    b = confirmed(client, world, user="kh2", lat=10.7830, lng=106.7050)
    rid = make_route(client, world, [a, b])["route_id"]
    f = lambda oid, who="ship1", reason="khách không nghe máy": client.post(  # noqa: E731
        f"{API}/routes/{rid}/orders/{oid}/fail", headers=world[who], json={"reason": reason})
    assert f(a["order_id"]).status_code == 409
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    assert f(a["order_id"], who="ship2").status_code == 403
    assert client.post(f"{API}/routes/{rid}/orders/{a['order_id']}/fail", headers=world["ship1"], json={}).status_code == 422
    r = f(a["order_id"])
    assert r.status_code == 200
    assert client.get(f"{API}/orders/{a['order_id']}", headers=world["kh1"]).json()["status"] == "FAILED"
    for who in ("nv1", "admin", "kh1"):
        assert any(n["type"] == "DELIVERY_FAILED" for n in notes(client, world, who)), who
    assert not any(n["type"] == "DELIVERY_FAILED" for n in notes(client, world, "kh2"))
    assert f(a["order_id"]).status_code == 409
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7830, "lng": 106.7050, "timestamp": iso(-10)})
    assert r.status_code == 200 and r.json()["arrived_stops"] == [b["order_code"]]
    assert client.post(f"{API}/routes/{rid}/orders/{b['order_id']}/deliver", headers=world["ship1"]).status_code == 200
    assert client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["status"] == "COMPLETED"
    assert client.get(f"{API}/orders/{b['order_id']}", headers=world["kh2"]).json()["status"] == "DELIVERED"


def test_all_stops_failed_completes_route(client, world):
    a = confirmed(client, world)
    rid = make_route(client, world, [a])["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    client.post(f"{API}/routes/{rid}/orders/{a['order_id']}/fail", headers=world["ship1"], json={"reason": "sai địa chỉ"})
    assert client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["status"] == "COMPLETED"
    assert client.get(f"{API}/shippers", headers=world["nv1"]).json()[0]["status"] == "AVAILABLE"
    trip_id = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["trip_id"]
    assert client.get(f"/api/v1/trips/{trip_id}/status", headers=world["nv1"]).json()["status"] == "COMPLETED"


def test_cancel_assigned_order_before_and_after_start(client, world):
    a, b = confirmed(client, world), confirmed(client, world, user="kh2", lat=10.79, lng=106.71)
    rid = make_route(client, world, [a, b])["route_id"]
    assert client.post(f"{API}/orders/{a['order_id']}/cancel", headers=world["kh1"], json={}).status_code == 409
    r = client.post(f"{API}/orders/{a['order_id']}/cancel", headers=world["nv1"], json={"reason": "khách yêu cầu"})
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    route = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()
    assert [s["status"] for s in route["stops"]] == ["CANCELLED", "PENDING"] and route["status"] == "PLANNED"
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    assert [o["status"] for o in client.get(f"{API}/orders", headers=world["nv1"]).json() if o["order_id"] == a["order_id"]] == ["CANCELLED"]
    assert client.post(f"{API}/orders/{b['order_id']}/cancel", headers=world["nv1"], json={}).status_code == 409


def test_cancel_last_assigned_order_frees_shipper(client, world):
    a = confirmed(client, world)
    rid = make_route(client, world, [a])["route_id"]
    client.post(f"{API}/orders/{a['order_id']}/cancel", headers=world["nv1"], json={})
    assert client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["status"] == "CANCELLED"
    assert client.get(f"{API}/shippers", headers=world["nv1"]).json()[0]["status"] == "AVAILABLE"


def test_existing_api_still_works_beside_extension(client, world):
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/trips", headers=world["nv1"]).status_code == 200
    assert client.get("/ext/").status_code == 200
    body = {"trip_id": "LEGACY_1", "depot": DEPOT, "stops": [{"order_id": "X1", "lat": 10.78, "lng": 106.70}]}
    assert client.post("/api/v1/trips", json=body).status_code == 401
    r = client.post("/api/v1/trips", json=body, headers=world["kh1"])
    assert r.status_code == 201


def test_failed_route_creation_leaves_no_orphan_trip(client, world, monkeypatch):
    from logistics.features.tracking.trip_state_service import trip_state_service
    a = confirmed(client, world)
    before = {t["trip_id"] for t in trip_state_service.list_trips()}
    from logistics.features.delivery_routes import routes_service
    monkeypatch.setattr(routes_service, "notify", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("lỗi giả lập")))
    with pytest.raises(RuntimeError):
        client_raise = type(client)(client.app, raise_server_exceptions=True)
        client_raise.post(f"{API}/routes", headers=world["nv1"], json={"shipper_id": shipper_id(client, world), "order_ids": [a["order_id"]], "depot": DEPOT})
    assert {t["trip_id"] for t in trip_state_service.list_trips()} == before
    assert client.get(f"{API}/orders/{a['order_id']}", headers=world["kh1"]).json()["status"] == "CONFIRMED"


def test_delete_trip_requires_staff_role(client, world):
    trip_id = _create_legacy_trip(client, world, "WS_DEL_NOAUTH")
    assert client.delete(f"{API}/trips/{trip_id}").status_code == 401
    assert client.delete(f"{API}/trips/{trip_id}", headers=world["kh1"]).status_code == 403
    assert client.get(f"/api/v1/trips/{trip_id}/status", headers=world["nv1"]).status_code == 200


def test_staff_can_delete_trip_then_it_is_gone(client, world):
    trip_id = _create_legacy_trip(client, world, "WS_DEL_OK")
    r = client.delete(f"{API}/trips/{trip_id}", headers=world["nv1"])
    assert r.status_code == 204
    assert client.get(f"/api/v1/trips/{trip_id}/status", headers=world["nv1"]).status_code == 404


def test_delete_unknown_trip_404(client, world):
    r = client.delete(f"{API}/trips/NOT_A_REAL_TRIP", headers=world["admin"])
    assert r.status_code == 404


def test_ws_trip_status_streams_current_state(client, world):
    trip_id = _create_legacy_trip(client, world, "WS_STREAM_1")
    with client.websocket_connect(f"{API}/ws/trips/{trip_id}", subprotocols=["bearer", world["nv1"]["Authorization"].split()[1]]) as ws:
        data = ws.receive_json()
        assert data["trip_id"] == trip_id
        assert data["status"] == "PLANNED"
        assert data["vehicle_id"] == "TRUCK_01"


def test_ws_trip_status_unknown_trip_closes_with_error(client, world):
    with client.websocket_connect(f"{API}/ws/trips/NO_SUCH_TRIP", subprotocols=["bearer", world["nv1"]["Authorization"].split()[1]]) as ws:
        data = ws.receive_json()
        assert data["status_code"] == 404
        with pytest.raises(Exception):
            ws.receive_json()


def test_gps_ping_creates_reopt_suggestion_when_current_order_runs_late(client, world, monkeypatch):
    rid, a, b, c = _setup_reopt_route(client, world, monkeypatch)
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009})
    assert r.status_code == 200, r.text
    assert r.json()["completed_stops"] == []

    assert client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["ship1"]).status_code == 403
    suggestions = client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json()
    assert len(suggestions) == 1
    s = suggestions[0]
    assert s["status"] == "PENDING" and "late" in s["trigger"]
    assert s["current_sequence"] == [a["order_code"], b["order_code"], c["order_code"]]
    assert s["proposed_sequence"] == [a["order_code"], c["order_code"], b["order_code"]]
    assert s["improvement_s"] > 60
    assert any(n["type"] == "REOPT_SUGGESTED" for n in notes(client, world, "nv1"))

    approved = client.post(f"{API}/routes/{rid}/reopt-suggestions/{s['suggestion_id']}/approve", headers=world["nv1"])
    assert approved.status_code == 200 and approved.json()["status"] == "APPROVED"

    route = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()
    ordered_codes = [st["order_code"] for st in sorted(route["stops"], key=lambda s: s["seq"])]
    assert ordered_codes == [a["order_code"], c["order_code"], b["order_code"]]

    again = client.post(f"{API}/routes/{rid}/reopt-suggestions/{s['suggestion_id']}/reject", headers=world["nv1"])
    assert again.status_code == 409


def test_reopt_does_not_pile_up_duplicate_pending_suggestions(client, world, monkeypatch):
    import dataclasses

    from logistics.core.db import get_db
    from logistics.features.delivery_routes import reopt_service
    from logistics.features.delivery_routes.routes_service import get_route

    rid, a, b, c = _setup_reopt_route(client, world, monkeypatch)
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009})
    first = client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json()
    assert len(first) == 1

    monkeypatch.setattr(reopt_service, "REOPT_CFG", dataclasses.replace(reopt_service.REOPT_CFG, min_interval_s=0.0))
    db = get_db()
    reopt_service.evaluate_and_maybe_suggest(db, get_route(db, rid))

    again = client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json()
    assert len(again) == 1
    assert again[0]["suggestion_id"] == first[0]["suggestion_id"]


def test_reopt_suggestion_can_be_rejected_and_keeps_original_order(client, world, monkeypatch):
    rid, a, b, c = _setup_reopt_route(client, world, monkeypatch)
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009})
    s = client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json()[0]

    rejected = client.post(f"{API}/routes/{rid}/reopt-suggestions/{s['suggestion_id']}/reject", headers=world["nv1"])
    assert rejected.status_code == 200 and rejected.json()["status"] == "REJECTED"

    route = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()
    ordered_codes = [st["order_code"] for st in sorted(route["stops"], key=lambda s: s["seq"])]
    assert ordered_codes == [a["order_code"], b["order_code"], c["order_code"]]


def test_eta_history_reads_back_what_gps_pings_recorded(client, world):
    a = confirmed(client, world, lat=10.7790, lng=106.7020)
    b = confirmed(client, world, user="kh2", lat=10.7830, lng=106.7050)
    route = make_route(client, world, [a, b])
    rid = route["route_id"]
    assert client.get(f"{API}/routes/{rid}/eta-history", headers=world["nv1"]).json() == []
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009})

    assert client.get(f"{API}/routes/{rid}/eta-history", headers=world["kh1"]).status_code == 403
    assert client.get(f"{API}/routes/{rid}/eta-history", headers=world["ship2"]).status_code == 403
    hist = client.get(f"{API}/routes/{rid}/eta-history", headers=world["ship1"]).json()
    assert len(hist) == 1 and hist[0]["order_code"] == a["order_code"] and hist[0]["eta_min"] is not None
    assert client.get(f"{API}/routes/{rid}/eta-history", headers=world["nv1"]).json() == hist
    assert client.get(f"{API}/routes/99999/eta-history", headers=world["nv1"]).status_code == 404


def test_reopt_not_triggered_when_osrm_unavailable(client, world):
    a = confirmed(client, world, lat=10.771, lng=106.701, deadline=iso(10))
    b = confirmed(client, world, user="kh2", lat=10.772, lng=106.702, deadline=iso(10))
    c = confirmed(client, world, lat=10.773, lng=106.703, deadline=iso(10))
    rid = make_route(client, world, [a, b, c], optimize=False)["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009})
    assert r.status_code == 200, r.text
    assert client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json() == []


def test_gps_far_off_segment_triggers_off_route_reopt_suggestion_without_lateness(client, world, monkeypatch):
    from logistics.features.delivery_routes import reopt_service
    monkeypatch.setattr(reopt_service, "matrices_from_osrm", _fake_matrices)
    a = confirmed(client, world, user="kh1", lat=10.771, lng=106.701, deadline=iso(100_000), name="A")
    b = confirmed(client, world, user="kh2", lat=10.772, lng=106.702, deadline=iso(100_000), name="B")
    c = confirmed(client, world, user="kh1", lat=10.773, lng=106.703, deadline=iso(100_000), name="C")
    route = make_route(client, world, [a, b, c], optimize=False)
    rid = route["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200

    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7130})
    assert r.status_code == 200, r.text

    suggestions = client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json()
    assert len(suggestions) == 1
    assert suggestions[0]["trigger"] == "off_route"


def test_gps_within_off_route_threshold_does_not_trigger_reopt(client, world, monkeypatch):
    from logistics.features.delivery_routes import reopt_service
    monkeypatch.setattr(reopt_service, "matrices_from_osrm", _fake_matrices)
    a = confirmed(client, world, user="kh1", lat=10.771, lng=106.701, deadline=iso(100_000), name="A")
    b = confirmed(client, world, user="kh2", lat=10.772, lng=106.702, deadline=iso(100_000), name="B")
    c = confirmed(client, world, user="kh1", lat=10.773, lng=106.703, deadline=iso(100_000), name="C")
    route = make_route(client, world, [a, b, c], optimize=False)
    rid = route["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200

    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009})
    assert r.status_code == 200, r.text
    assert client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json() == []


def test_report_exception_requires_route_ownership_for_shipper(client, world):
    a = confirmed(client, world, lat=10.779, lng=106.702)
    b = confirmed(client, world, user="kh2", lat=10.783, lng=106.705)
    rid = make_route(client, world, [a, b])["route_id"]

    r = client.post(f"{API}/routes/{rid}/exceptions", headers=world["ship2"],
                    json={"category": "CUSTOMER_UNAVAILABLE", "note": "không ai ở nhà"})
    assert r.status_code == 403

    r = client.post(f"{API}/routes/{rid}/exceptions", headers=world["ship1"],
                    json={"category": "CUSTOMER_UNAVAILABLE", "order_id": a["order_id"], "note": "không ai ở nhà"})
    assert r.status_code == 201, r.text
    assert r.json()["category"] == "CUSTOMER_UNAVAILABLE" and r.json()["status"] == "OPEN"
    assert any(n["type"] == "EXCEPTION_REPORTED" for n in notes(client, world, "nv1"))


def test_report_exception_rejects_unknown_category_and_foreign_order(client, world):
    a = confirmed(client, world, lat=10.779, lng=106.702)
    b = confirmed(client, world, user="kh2", lat=10.783, lng=106.705)
    other = confirmed(client, world, lat=10.790, lng=106.710)
    rid = make_route(client, world, [a, b])["route_id"]

    r = client.post(f"{API}/routes/{rid}/exceptions", headers=world["ship1"], json={"category": "NOPE"})
    assert r.status_code == 422

    r = client.post(f"{API}/routes/{rid}/exceptions", headers=world["ship1"],
                    json={"category": "WRONG_ADDRESS", "order_id": other["order_id"]})
    assert r.status_code == 404


def test_vehicle_breakdown_marks_maintenance_and_does_not_reorder_the_broken_truck(client, world):
    sid = shipper_id(client, world, 0)
    veh = give_vehicle(client, world, sid, "59X1-99999", capacity_kg=500)
    a = confirmed(client, world, user="kh1", lat=10.771, lng=106.701, name="A")
    b = confirmed(client, world, user="kh2", lat=10.772, lng=106.702, name="B")
    rid = make_route(client, world, [a, b], optimize=False)["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    r = client.post(f"{API}/routes/{rid}/exceptions", headers=world["ship1"], json={"category": "VEHICLE_BREAKDOWN", "note": "xe chết máy"})
    assert r.status_code == 201, r.text
    assert client.get(f"{API}/vehicles/{veh['vehicle_id']}", headers=world["nv1"]).json()["status"] == "MAINTENANCE"
    assert client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json() == []
    assert any(n["type"] == "RESCUE_PROPOSED" for n in client.get(f"{API}/notifications", headers=world["nv1"]).json())


def test_resolve_exception_requires_staff_and_is_idempotent(client, world):
    a = confirmed(client, world, lat=10.779, lng=106.702)
    b = confirmed(client, world, user="kh2", lat=10.783, lng=106.705)
    rid = make_route(client, world, [a, b])["route_id"]
    exc = client.post(f"{API}/routes/{rid}/exceptions", headers=world["ship1"],
                      json={"category": "GPS_LOST"}).json()

    assert client.post(f"{API}/exceptions/{exc['exception_id']}/resolve", headers=world["ship1"]).status_code == 403
    r = client.post(f"{API}/exceptions/{exc['exception_id']}/resolve", headers=world["nv1"])
    assert r.status_code == 200 and r.json()["status"] == "RESOLVED"
    again = client.post(f"{API}/exceptions/{exc['exception_id']}/resolve", headers=world["nv1"])
    assert again.status_code == 409


def test_list_exceptions_scopes_to_owning_shipper(client, world):
    a = confirmed(client, world, lat=10.779, lng=106.702)
    b = confirmed(client, world, user="kh2", lat=10.783, lng=106.705)
    rid1 = make_route(client, world, [a, b], shipper=0)["route_id"]
    c = confirmed(client, world, lat=10.780, lng=106.703)
    d = confirmed(client, world, user="kh2", lat=10.784, lng=106.706)
    rid2 = make_route(client, world, [c, d], shipper=1)["route_id"]

    client.post(f"{API}/routes/{rid1}/exceptions", headers=world["ship1"], json={"category": "GPS_LOST"})
    client.post(f"{API}/routes/{rid2}/exceptions", headers=world["ship2"], json={"category": "WRONG_ADDRESS"})

    mine = client.get(f"{API}/exceptions", headers=world["ship1"]).json()
    assert len(mine) == 1 and mine[0]["category"] == "GPS_LOST"
    allx = client.get(f"{API}/exceptions", headers=world["nv1"]).json()
    assert len(allx) == 2


def test_simulate_vehicle_delay_can_turn_an_on_time_stop_late(client, world, monkeypatch):
    from logistics.features.simulation import simulation_service
    monkeypatch.setattr(simulation_service, "matrices_from_osrm", _fake_matrices)
    a = confirmed(client, world, user="kh1", lat=10.771, lng=106.701, deadline=iso(100_000), name="A")
    b = confirmed(client, world, user="kh2", lat=10.772, lng=106.702, deadline=iso(1_050 + 2 * 120), name="B")
    c = confirmed(client, world, user="kh1", lat=10.773, lng=106.703, deadline=iso(100_000), name="C")
    rid = make_route(client, world, [a, b, c], optimize=False)["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200

    r = client.post(f"{API}/routes/{rid}/simulate", headers=world["ship1"],
                    json={"scenario": "vehicle_delay", "vehicle_delay_min": 1})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["baseline"]["late_count"] == 0
    assert body["result"]["late_count"] == 1
    assert body["delta"]["late_count"] == 1
    assert body["delta"]["time_s"] == pytest.approx(0.0)
    assert body["result"]["sequence"] == body["baseline"]["sequence"] == [a["order_code"], b["order_code"], c["order_code"]]

    assert client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json() == []
    route_after = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()
    ordered = [s["order_code"] for s in sorted(route_after["stops"], key=lambda s: s["seq"])]
    assert ordered == [a["order_code"], b["order_code"], c["order_code"]]


def test_simulate_remove_order_reduces_total_time_and_excludes_it(client, world, monkeypatch):
    from logistics.features.simulation import simulation_service
    monkeypatch.setattr(simulation_service, "matrices_from_osrm", _euclid_matrices)
    a = confirmed(client, world, user="kh1", lat=10.7800, lng=106.7020, deadline=iso(100_000), name="A")
    b = confirmed(client, world, user="kh2", lat=10.8200, lng=106.7400, deadline=iso(100_000), name="B")
    rid = make_route(client, world, [a, b], optimize=False)["route_id"]

    r = client.post(f"{API}/routes/{rid}/simulate", headers=world["nv1"],
                    json={"scenario": "remove_order", "remove_order_id": b["order_id"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["result"]["sequence"] == [a["order_code"]]
    assert body["result"]["total_time_s"] < body["baseline"]["total_time_s"]
    assert body["delta"]["time_s"] < 0


def test_simulate_add_order_finds_best_insertion(client, world, monkeypatch):
    from logistics.features.simulation import simulation_service
    monkeypatch.setattr(simulation_service, "matrices_from_osrm", _euclid_matrices)
    a = confirmed(client, world, lat=10.7800, lng=106.7020, deadline=iso(100_000), name="A")
    rid = make_route(client, world, [a], optimize=False)["route_id"]

    r = client.post(f"{API}/routes/{rid}/simulate", headers=world["nv1"],
                    json={"scenario": "add_order", "add_order": {"lat": 10.7810, "lng": 106.7030}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["feasible"] is True
    assert "__NEW__" in body["result"]["sequence"]
    assert len(body["result"]["sequence"]) == 2
    assert body["result"]["total_time_s"] > body["baseline"]["total_time_s"]


def test_simulate_rejects_bad_input_and_foreign_route(client, world):
    a = confirmed(client, world, lat=10.779, lng=106.702)
    b = confirmed(client, world, user="kh2", lat=10.783, lng=106.705)
    rid = make_route(client, world, [a, b])["route_id"]

    assert client.post(f"{API}/routes/{rid}/simulate", headers=world["ship2"],
                       json={"scenario": "vehicle_delay", "vehicle_delay_min": 5}).status_code == 403
    assert client.post(f"{API}/routes/{rid}/simulate", headers=world["ship1"],
                       json={"scenario": "nope"}).status_code == 422
    assert client.post(f"{API}/routes/{rid}/simulate", headers=world["ship1"],
                       json={"scenario": "remove_order", "remove_order_id": 999999}).status_code == 404


def test_audit_log_records_route_creation_reopt_decision_and_exceptions(client, world, monkeypatch):
    from logistics.features.delivery_routes import reopt_service
    monkeypatch.setattr(reopt_service, "matrices_from_osrm", _fake_matrices)
    nv1_id = client.get(f"{API}/auth/me", headers=world["nv1"]).json()["user_id"]

    a = confirmed(client, world, user="kh1", lat=10.771, lng=106.701, deadline=iso(2000), name="A")
    b = confirmed(client, world, user="kh2", lat=10.772, lng=106.702, deadline=iso(950), name="B")
    c = confirmed(client, world, user="kh1", lat=10.773, lng=106.703, deadline=iso(10_000), name="C")
    route = make_route(client, world, [a, b, c], optimize=False)
    rid = route["route_id"]

    log = client.get(f"{API}/audit-log", headers=world["nv1"], params={"entity_type": "route"}).json()
    assert any(e["action"] == "ROUTE_CREATED" and e["entity_id"] == rid and e["actor_user_id"] == nv1_id
              for e in log)

    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009})
    s = client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json()[0]
    client.post(f"{API}/routes/{rid}/reopt-suggestions/{s['suggestion_id']}/approve", headers=world["nv1"])

    log = client.get(f"{API}/audit-log", headers=world["nv1"],
                     params={"entity_type": "reopt_suggestion", "entity_id": s["suggestion_id"]}).json()
    assert len(log) == 1 and log[0]["action"] == "REOPT_APPROVED" and log[0]["actor_user_id"] == nv1_id

    exc_r = client.post(f"{API}/routes/{rid}/exceptions", headers=world["ship1"],
                        json={"category": "WRONG_ADDRESS", "note": "sai số nhà"})
    assert exc_r.status_code == 201, exc_r.text
    exc = exc_r.json()
    resolve_r = client.post(f"{API}/exceptions/{exc['exception_id']}/resolve", headers=world["nv1"])
    assert resolve_r.status_code == 200, resolve_r.text

    log = client.get(f"{API}/audit-log", headers=world["nv1"],
                     params={"entity_type": "exception", "entity_id": exc["exception_id"]}).json()
    actions = [e["action"] for e in log]
    assert actions == ["EXCEPTION_RESOLVED", "EXCEPTION_REPORTED"]


def test_audit_log_requires_staff(client, world):
    assert client.get(f"{API}/audit-log", headers=world["kh1"]).status_code == 403
    assert client.get(f"{API}/audit-log", headers=world["ship1"]).status_code == 403


def test_add_order_to_route_appends_to_route_stops_and_legacy_trip(client, world):
    a = confirmed(client, world, lat=10.779, lng=106.702, name="A")
    rid = make_route(client, world, [a])["route_id"]
    b = confirmed(client, world, user="kh2", lat=10.783, lng=106.705, name="B")

    assert client.post(f"{API}/routes/{rid}/orders", headers=world["ship1"],
                       json={"order_id": b["order_id"]}).status_code == 403

    r = client.post(f"{API}/routes/{rid}/orders", headers=world["nv1"], json={"order_id": b["order_id"]})
    assert r.status_code == 201, r.text
    route = r.json()
    assert [s["order_code"] for s in route["stops"]] == [a["order_code"], b["order_code"]]
    assert client.get(f"{API}/orders/{b['order_id']}", headers=world["kh2"]).json()["status"] == "ASSIGNED"

    trip_id = route["trip_id"]
    assert _trip_stop_codes(trip_id, "PENDING") == [a["order_code"], b["order_code"]]


def test_add_order_to_route_rejects_unconfirmed_order_and_unknown_route(client, world):
    a = confirmed(client, world)
    rid = make_route(client, world, [a])["route_id"]
    unconfirmed = new_order(client, world, user="kh2", lat=10.79, lng=106.71, name="Chưa xác nhận")

    r = client.post(f"{API}/routes/{rid}/orders", headers=world["nv1"], json={"order_id": unconfirmed["order_id"]})
    assert r.status_code == 409, r.text
    assert client.post(f"{API}/routes/{rid}/orders", headers=world["nv1"], json={"order_id": 999999}).status_code == 404
    assert client.post(f"{API}/routes/99999/orders", headers=world["nv1"], json={"order_id": a["order_id"]}).status_code == 404


def test_add_order_to_route_triggers_reopt_suggestion_when_better_order_exists(client, world, monkeypatch):
    from logistics.features.delivery_routes import reopt_service
    monkeypatch.setattr(reopt_service, "matrices_from_osrm", _fake_matrices)
    a = confirmed(client, world, user="kh1", lat=10.771, lng=106.701, deadline=iso(100_000), name="A")
    b = confirmed(client, world, user="kh2", lat=10.772, lng=106.702, deadline=iso(100_000), name="B")
    route = make_route(client, world, [a, b], optimize=False)
    rid = route["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200

    c = confirmed(client, world, user="kh1", lat=10.773, lng=106.703, deadline=iso(100_000), name="C")
    r = client.post(f"{API}/routes/{rid}/orders", headers=world["nv1"], json={"order_id": c["order_id"]})
    assert r.status_code == 201, r.text
    assert [s["order_code"] for s in r.json()["stops"]] == [a["order_code"], b["order_code"], c["order_code"]]

    suggestions = client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json()
    assert len(suggestions) == 1 and suggestions[0]["trigger"] == "new_order"


def test_reopt_approve_also_reorders_legacy_trip_stops(client, world, monkeypatch):
    rid, a, b, c = _setup_reopt_route(client, world, monkeypatch)
    trip_id = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["trip_id"]
    assert _trip_stop_codes(trip_id, "PENDING") == [a["order_code"], b["order_code"], c["order_code"]]

    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.7769, "lng": 106.7009})
    s = client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json()[0]
    assert s["proposed_sequence"] == [a["order_code"], c["order_code"], b["order_code"]]
    approved = client.post(f"{API}/routes/{rid}/reopt-suggestions/{s['suggestion_id']}/approve", headers=world["nv1"])
    assert approved.status_code == 200

    assert _trip_stop_codes(trip_id, "PENDING") == [a["order_code"], c["order_code"], b["order_code"]]


def test_apply_simulation_remove_order_updates_route_stops_and_legacy_trip(client, world):
    a = confirmed(client, world, lat=10.7800, lng=106.7020, name="A")
    b = confirmed(client, world, user="kh2", lat=10.8200, lng=106.7400, name="B")
    rid = make_route(client, world, [a, b], optimize=False)["route_id"]
    trip_id = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["trip_id"]

    r = client.post(f"{API}/routes/{rid}/simulate/apply", headers=world["nv1"],
                    json={"scenario": "remove_order", "remove_order_id": b["order_id"]})
    assert r.status_code == 200, r.text
    route = r.json()
    assert {s["order_code"]: s["status"] for s in route["stops"]} == {a["order_code"]: "PENDING", b["order_code"]: "CANCELLED"}
    assert client.get(f"{API}/orders/{b['order_id']}", headers=world["kh2"]).json()["status"] == "CANCELLED"
    assert _trip_stop_codes(trip_id, "PENDING") == [a["order_code"]]


def test_apply_simulation_remove_order_last_stop_cancels_whole_route(client, world):
    a = confirmed(client, world, lat=10.7800, lng=106.7020, name="A")
    rid = make_route(client, world, [a], optimize=False)["route_id"]
    shipper_id = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["shipper_id"]

    r = client.post(f"{API}/routes/{rid}/simulate/apply", headers=world["nv1"],
                    json={"scenario": "remove_order", "remove_order_id": a["order_id"]})
    assert r.status_code == 200, r.text
    route = r.json()
    assert route["status"] == "CANCELLED"
    assert client.get(f"{API}/orders/{a['order_id']}", headers=world["nv1"]).json()["status"] == "CANCELLED"
    shippers = client.get(f"{API}/shippers", headers=world["nv1"]).json()
    assert next(s for s in shippers if s["shipper_id"] == shipper_id)["status"] == "AVAILABLE"


def test_apply_simulation_remove_order_rejects_route_already_in_progress(client, world):
    a = confirmed(client, world, lat=10.779, lng=106.702)
    b = confirmed(client, world, user="kh2", lat=10.783, lng=106.705)
    rid = make_route(client, world, [a, b])["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200

    r = client.post(f"{API}/routes/{rid}/simulate/apply", headers=world["nv1"],
                    json={"scenario": "remove_order", "remove_order_id": b["order_id"]})
    assert r.status_code == 409, r.text


def test_apply_simulation_add_order_inserts_at_best_position_and_syncs_legacy(client, world, monkeypatch):
    from logistics.features.simulation import simulation_service
    monkeypatch.setattr(simulation_service, "matrices_from_osrm", _euclid_matrices)
    a = confirmed(client, world, lat=10.7800, lng=106.7020, name="A")
    rid = make_route(client, world, [a], optimize=False)["route_id"]
    trip_id = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["trip_id"]
    near = confirmed(client, world, user="kh2", lat=DEPOT["lat"] + 0.0005, lng=DEPOT["lng"] + 0.0005, name="Gần kho")

    r = client.post(f"{API}/routes/{rid}/simulate/apply", headers=world["nv1"],
                    json={"scenario": "add_order", "add_order_id": near["order_id"]})
    assert r.status_code == 200, r.text
    route = r.json()
    assert [s["order_code"] for s in route["stops"]] == [near["order_code"], a["order_code"]]
    assert client.get(f"{API}/orders/{near['order_id']}", headers=world["kh2"]).json()["status"] == "ASSIGNED"
    assert _trip_stop_codes(trip_id, "PENDING") == [near["order_code"], a["order_code"]]


def test_apply_simulation_rejects_vehicle_delay_and_bad_role(client, world):
    a = confirmed(client, world, lat=10.779, lng=106.702)
    b = confirmed(client, world, user="kh2", lat=10.783, lng=106.705)
    rid = make_route(client, world, [a, b])["route_id"]

    assert client.post(f"{API}/routes/{rid}/simulate/apply", headers=world["nv1"],
                       json={"scenario": "vehicle_delay"}).status_code == 422
    assert client.post(f"{API}/routes/{rid}/simulate/apply", headers=world["ship1"],
                       json={"scenario": "remove_order", "remove_order_id": b["order_id"]}).status_code == 403
    assert client.post(f"{API}/routes/{rid}/simulate/apply", headers=world["nv1"],
                       json={"scenario": "remove_order", "remove_order_id": 999999}).status_code == 404


def test_route_passes_order_service_time_to_eta_trip(client, world):
    from logistics.features.tracking import eta_gateway as legacy
    a = confirmed(client, world, lat=10.779, lng=106.702, name="A")
    rid = make_route(client, world, [a])["route_id"]
    b = confirmed(client, world, user="kh2", lat=10.783, lng=106.705, name="B")
    route = client.post(f"{API}/routes/{rid}/orders", headers=world["nv1"], json={"order_id": b["order_id"]}).json()
    stops = legacy.get_trip(route["trip_id"])["stops"]
    expected = {o["order_code"]: client.get(f"{API}/orders/{o['order_id']}", headers=world["nv1"]).json()["service_s"]
                for o in (a, b)}
    assert {s["order_id"]: s["service_s"] for s in stops} == expected and all(v > 0 for v in expected.values())


def test_monitor_geometry_is_simplified_server_side():
    from logistics.features.delivery_routes.routes_service import simplify_linestring
    straight = [[106.70 + i * 1e-4, 10.77] for i in range(500)] + [[106.80, 10.80]]
    out = simplify_linestring({"type": "LineString", "coordinates": straight})
    assert out["coordinates"] == [straight[0], straight[499], straight[500]]
    assert simplify_linestring(None) is None


def test_gps_does_not_ask_osrm_again_right_after_a_reopt(client, world, monkeypatch):
    rid, *_ = _setup_reopt_route(client, world, monkeypatch)
    calls = _count_matrix_calls(monkeypatch, fails=False)
    for i in range(3):
        _ping(client, world, rid, i)
    assert len(calls) == 1


def test_gps_stops_asking_a_dead_osrm_for_a_while(client, world, monkeypatch):
    from logistics.features.delivery_routes import reopt_service
    rid, *_ = _setup_reopt_route(client, world, monkeypatch)
    calls = _count_matrix_calls(monkeypatch, fails=True)
    for i in range(3):
        _ping(client, world, rid, i)
    assert len(calls) == 1
    reopt_service.osrm_pause.reset()
    _ping(client, world, rid, 3)
    assert len(calls) == 2
