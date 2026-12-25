import json
import sqlite3

import pytest

from conftest import PASSWORD, _login
from instant_orders import API, ids

NEW = {"username": "moi1", "password": PASSWORD, "full_name": "Người mới", "role": "shipper", "vehicle_id": "XM"}


def post(client, h, path, body=None, who="nv1"):
    return client.post(f"{API}{path}", headers=h[who], json=body)


def signup(client, h):
    r = client.post(f"{API}/auth/register", json=NEW)
    assert r.status_code == 201, r.text
    return r.json()


def pending(client, h):
    return [u["username"] for u in client.get(f"{API}/shippers/pending", headers=h["nv1"]).json()]


def user_id(client, h, name):
    return next(u["user_id"] for u in client.get(f"{API}/users", headers=h["admin"]).json() if u["username"] == name)


def try_login(client, name):
    return client.post(f"{API}/auth/login", json={"username": name, "password": PASSWORD})


def log(client, h, **params):
    return client.get(f"{API}/audit-log", headers=h["admin"], params=params).json()


def test_locked_shipper_is_not_waiting_for_approval(client, world):
    me = signup(client, world)
    assert me["pending_approval"] is True and "chờ" in try_login(client, "moi1").json()["detail"]
    sid = ids(client, world)["SHIP1"]
    assert post(client, world, f"/users/{user_id(client, world, 'ship1')}/lock", who="admin").status_code == 200
    assert pending(client, world) == ["moi1"]
    detail = try_login(client, "ship1").json()["detail"]
    assert "khoá" in detail and "duyệt" not in detail
    for action in ("approve", "reject"):
        assert post(client, world, f"/shippers/{sid}/{action}").status_code == 404
    assert user_id(client, world, "ship1")


def test_approve_and_reject_new_shippers(client, world, db):
    sid = signup(client, world)["shipper"]["shipper_id"]
    r = post(client, world, f"/shippers/{sid}/approve")
    assert r.status_code == 200 and r.json()["pending_approval"] is False and try_login(client, "moi1").status_code == 200
    NEW2 = {**NEW, "username": "moi2"}
    sid2 = client.post(f"{API}/auth/register", json=NEW2).json()["shipper"]["shipper_id"]
    v = post(client, world, "/vehicles", {"plate_number": "GAN-1", "vehicle_type": "VAN"}).json()
    post(client, world, f"/vehicles/{v['vehicle_id']}/assign", {"shipper_id": sid2})
    assert post(client, world, f"/shippers/{sid2}/reject").status_code == 204
    assert not db.one("SELECT 1 FROM users WHERE username = 'moi2'")


def test_manager_cannot_open_what_the_admin_locked(client, world):
    sid, uid = ids(client, world)["SHIP1"], user_id(client, world, "ship1")
    post(client, world, f"/users/{uid}/lock", who="admin")
    post(client, world, f"/shippers/{sid}/lock")
    r = post(client, world, f"/shippers/{sid}/unlock")
    assert r.status_code == 403 and "quản trị" in r.json()["detail"].lower()
    assert post(client, world, f"/users/{uid}/unlock", who="admin").status_code == 200
    assert post(client, world, f"/shippers/{sid}/lock").status_code == 200
    assert post(client, world, f"/shippers/{sid}/unlock").status_code == 200


@pytest.mark.parametrize("by", ["admin", "nv1"])
def test_locking_ends_old_sessions_for_good(client, world, by):
    sid, uid = ids(client, world)["SHIP1"], user_id(client, world, "ship1")
    base = f"/users/{uid}" if by == "admin" else f"/shippers/{sid}"
    post(client, world, f"{base}/lock", who=by)
    post(client, world, f"{base}/unlock", who=by)
    assert client.get(f"{API}/auth/me", headers=world["ship1"]).status_code == 401
    assert client.get(f"{API}/auth/me", headers=_login(client, "ship1")).status_code == 200


def test_old_database_is_split_once(tmp_path):
    from logistics.core.db import ExtDB
    path = str(tmp_path / "cu.db")
    db = ExtDB(path)
    shipper = db.one("SELECT role_id FROM roles WHERE role_name = 'shipper'")["role_id"]
    customer = db.one("SELECT role_id FROM roles WHERE role_name = 'customer'")["role_id"]
    for uid, name, role, active in ((1, "moi", shipper, 0), (2, "cu", shipper, 0), (3, "bi_admin_khoa", shipper, 0), (4, "khach", customer, 0),
                                    (5, "dang_lam", shipper, 1), (6, "doi_mk", shipper, 0)):
        db.execute("INSERT INTO users(user_id, username, password_hash, role_id, full_name, is_active, created_at) VALUES (?,?,'x',?,?,?,'2026-12-01')",
                   (uid, name, role, name, active))
        if role == shipper:
            db.execute("INSERT INTO shippers(shipper_id, user_id, vehicle_id) VALUES (?,?,'X')", (uid, uid))
    db.execute("INSERT INTO routes(shipper_id, depot_lat, depot_lng, created_at) VALUES (2,1,1,'2026-12-01')")
    db.execute("INSERT INTO audit_log(actor_user_id, action, entity_type, entity_id, created_at) VALUES (5,'USER_LOCKED','user',3,'2026-12-01')")
    db.execute("UPDATE users SET tokens_valid_after = 5 WHERE user_id = 6")
    db.close()
    raw = sqlite3.connect(path)
    for col in ("pending_approval", "locked_by_admin"):
        raw.execute(f"ALTER TABLE users DROP COLUMN {col}")
    raw.commit()
    raw.close()
    for _ in range(2):
        db = ExtDB(path)
        got = {u["username"]: (u["pending_approval"], u["locked_by_admin"]) for u in db.all("SELECT * FROM users")}
        assert got == {"moi": (1, 0), "cu": (0, 0), "bi_admin_khoa": (0, 1), "khach": (0, 0), "dang_lam": (0, 0), "doi_mk": (0, 0)}
        db.close()


def test_password_set_by_admin_must_be_changed(client, world):
    body = {"username": "ql2", "password": "matkhau-admin-dat", "role": "manager", "full_name": "  Lê Hai  "}
    made = post(client, world, "/users", body, who="admin").json()
    assert made["full_name"] == "Lê Hai"
    got = client.post(f"{API}/auth/login", json={"username": "ql2", "password": body["password"]}).json()
    assert got["temporary_password"] is True
    h = {"Authorization": f"Bearer {got['token']}"}
    assert client.get(f"{API}/orders", headers=h).status_code == 403
    r = client.post(f"{API}/auth/change-password", headers=h, json={"current_password": body["password"], "new_password": "tu-minh-dat-1"})
    assert client.get(f"{API}/orders", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200


@pytest.mark.parametrize("extra", [{"full_name": "   "}, {"phone": "abc"}, {"phone": "123"}])
def test_blank_name_or_nonsense_phone_is_refused(client, world, extra):
    body = {"username": "xx1", "password": PASSWORD, "full_name": "A", **extra}
    assert client.post(f"{API}/auth/register", json=body).status_code == 422
    assert post(client, world, "/users", {**body, "role": "manager"}, who="admin").status_code == 422
    assert client.put(f"{API}/customers/me", headers=world["kh1"], json=extra).status_code == 422
    assert client.put(f"{API}/shippers/{ids(client, world)['SHIP1']}", headers=world["nv1"], json=extra).status_code == 422


def test_every_important_action_is_logged_with_who_did_it(client, world):
    sid, sid2 = ids(client, world)["SHIP1"], signup(client, world)["shipper"]["shipper_id"]
    sid3 = client.post(f"{API}/auth/register", json={**NEW, "username": "moi3"}).json()["shipper"]["shipper_id"]
    post(client, world, "/users", {"username": "ql3", "password": "mat-khau-bi-mat", "role": "manager", "full_name": "QL Ba"}, who="admin")
    post(client, world, f"/shippers/{sid2}/approve")
    post(client, world, f"/shippers/{sid3}/reject")
    client.put(f"{API}/shippers/{sid}", headers=world["nv1"], json={"phone": "0909000111"})
    v = post(client, world, "/vehicles", {"plate_number": "NK-1", "vehicle_type": "VAN"}).json()["vehicle_id"]
    client.put(f"{API}/vehicles/{v}", headers=world["nv1"], json={"capacity_kg": 9})
    post(client, world, f"/vehicles/{v}/assign", {"shipper_id": sid2})
    post(client, world, f"/vehicles/{v}/unassign")
    d = post(client, world, "/depots", {"name": "Kho NK", "lat": 10.7769, "lng": 106.7009}).json()["depot_id"]
    client.put(f"{API}/vehicles/{v}/depot", headers=world["nv1"], json={"depot_id": d})
    client.delete(f"{API}/vehicles/{v}", headers=world["nv1"])
    client.delete(f"{API}/depots/{d}", headers=world["nv1"])
    client.put(f"{API}/cost-rates", headers=world["nv1"], json={"vehicle_type": "VAN", "per_km": 1, "per_hour": 2})
    z = post(client, world, "/restricted-zones", {"name": "Cấm", "vehicle_types": ["TRUCK"], "center_lat": 10.7, "center_lng": 106.7,
                                                  "radius_m": 100}).json()["zone_id"]
    client.put(f"{API}/restricted-zones/{z}", headers=world["nv1"], json={"radius_m": 200})
    client.delete(f"{API}/restricted-zones/{z}", headers=world["nv1"])
    o = client.post(f"{API}/orders", headers=world["kh1"], json={"items": [{"item_name": "A"}], "delivery_address": "Q3", "lat": 10.78, "lng": 106.69}).json()
    client.put(f"{API}/orders/{o['order_id']}", headers=world["kh1"], json={"note": "gọi trước"})
    post(client, world, f"/orders/{o['order_id']}/confirm")
    post(client, world, f"/orders/{o['order_id']}/cancel", {"reason": "thử"})
    post(client, world, f"/shippers/{sid}/lock")
    post(client, world, f"/shippers/{sid}/unlock")
    rows = log(client, world, limit=500)
    by = {}
    for r in rows:
        by.setdefault(r["action"], r)
    for action, who in {"USER_CREATED": "Admin", "SHIPPER_APPROVED": "NV1", "SHIPPER_REJECTED": "NV1", "SHIPPER_UPDATED": "NV1",
                        "VEHICLE_CREATED": "NV1", "VEHICLE_UPDATED": "NV1", "VEHICLE_ASSIGNED": "NV1", "VEHICLE_UNASSIGNED": "NV1",
                        "VEHICLE_DEPOT_SET": "NV1", "VEHICLE_DELETED": "NV1", "DEPOT_CREATED": "NV1", "DEPOT_DELETED": "NV1",
                        "COST_RATE_SET": "NV1", "ZONE_CREATED": "NV1", "ZONE_UPDATED": "NV1", "ZONE_DELETED": "NV1",
                        "ORDER_UPDATED": "KH1", "ORDER_CONFIRMED": "NV1", "ORDER_CANCELLED": "NV1", "USER_LOCKED": "NV1",
                        "USER_UNLOCKED": "NV1"}.items():
        assert action in by, action
        assert by[action]["actor_name"] == who, action
        assert by[action]["detail"], action
    assert "moi3" in by["SHIPPER_REJECTED"]["detail"] and "NK-1" in by["VEHICLE_DELETED"]["detail"]
    text = json.dumps(rows)
    for secret in ("mat-khau-bi-mat", PASSWORD, "pbkdf2", "Bearer"):
        assert secret not in text


def test_a_refused_action_leaves_no_line(client, world):
    before = len(log(client, world, limit=1000))
    v = client.get(f"{API}/vehicles", headers=world["nv1"]).json()[0]["vehicle_id"]
    assert client.delete(f"{API}/vehicles/{v}", headers=world["nv1"]).status_code == 409
    assert post(client, world, "/vehicles", {"plate_number": "XE-TRUCK_A", "vehicle_type": "VAN"}).status_code == 409
    assert len(log(client, world, limit=1000)) == before


def test_log_can_be_filtered_and_paged(client, world):
    post(client, world, f"/users/{user_id(client, world, 'kh2')}/lock", who="admin")
    assert {r["actor_name"] for r in log(client, world, actor="NV1")} == {"NV1"}
    assert {r["actor_name"] for r in log(client, world, actor="admin1")} == {"Admin"}
    assert {r["entity_type"] for r in log(client, world, entity_type="vehicle")} == {"vehicle"}
    assert log(client, world, actor="100%") == []
    everything = [r["audit_id"] for r in log(client, world, limit=1000)]
    first = [r["audit_id"] for r in log(client, world, limit=3)]
    second = [r["audit_id"] for r in log(client, world, limit=3, before_id=first[-1])]
    assert first + second == everything[:6]
    assert client.get(f"{API}/audit-log", headers=world["kh1"]).status_code == 403
