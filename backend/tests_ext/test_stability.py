"""Rate limiting (đăng nhập, GPS) và idempotency (tạo đơn, gửi GPS)."""

import pytest

from conftest import PASSWORD

API = "/ext/api"
DEPOT = {"lat": 10.7769, "lng": 106.7009}


@pytest.fixture(autouse=True)
def _restore_rate_limits():
    """Vài test ở file này chỉnh trực tiếp limit/window_s của bộ giới hạn dùng chung để test nhanh
    hơn (không phải chờ đủ cửa sổ thời gian thật) — khôi phục lại giá trị gốc sau mỗi test để
    không ảnh hưởng tới các test khác chạy sau trong cùng phiên pytest."""
    from logistics_ext.core import ratelimit
    orig = (ratelimit.login_limiter.limit, ratelimit.login_limiter.window_s,
            ratelimit.gps_limiter.limit, ratelimit.gps_limiter.window_s)
    yield
    (ratelimit.login_limiter.limit, ratelimit.login_limiter.window_s,
     ratelimit.gps_limiter.limit, ratelimit.gps_limiter.window_s) = orig


def new_order_body(name="Hàng A"):
    return {"items": [{"item_name": name, "quantity": 2, "weight_kg": 1.5}], "delivery_address": "Quận 1",
            "lat": 10.7800, "lng": 106.7020}


def shipper_id(client, h, name_index=0):
    return client.get(f"{API}/shippers", headers=h["nv1"]).json()[name_index]["shipper_id"]


def make_route(client, h, orders, shipper=0):
    r = client.post(f"{API}/routes", headers=h["nv1"], json={
        "shipper_id": shipper_id(client, h, shipper), "order_ids": [o["order_id"] for o in orders],
        "depot": DEPOT, "optimize": False})
    assert r.status_code == 201, r.text
    return r.json()


# ---------- Rate limiting ----------

def test_login_rate_limit_blocks_repeated_wrong_password(client, world):
    # Giới hạn được đọc từ biến môi trường lúc import module, nên test chỉnh trực tiếp thuộc tính
    # của đối tượng dùng chung (thay vì chỉnh biến môi trường, lúc này không còn tác dụng).
    from logistics_ext.core import ratelimit
    ratelimit.login_limiter.limit, ratelimit.login_limiter.window_s = 3, 60.0
    ratelimit.login_limiter.reset()

    for _ in range(3):
        r = client.post(f"{API}/auth/login", json={"username": "kh1", "password": "sai-mat-khau"})
        assert r.status_code == 401, r.text

    r = client.post(f"{API}/auth/login", json={"username": "kh1", "password": PASSWORD})
    assert r.status_code == 429, r.text
    assert "quá nhiều" in r.json()["detail"].lower()


def test_login_rate_limit_is_per_account_not_whole_ip(client, world):
    """Dò mật khẩu một tài khoản bị chặn, nhưng tài khoản khác vẫn đăng nhập bình thường từ cùng IP."""
    from logistics_ext.core import ratelimit
    ratelimit.login_limiter.limit, ratelimit.login_limiter.window_s = 2, 60.0
    ratelimit.login_limiter.reset()

    for _ in range(2):
        client.post(f"{API}/auth/login", json={"username": "kh1", "password": "sai"})
    assert client.post(f"{API}/auth/login", json={"username": "kh1", "password": PASSWORD}).status_code == 429

    r = client.post(f"{API}/auth/login", json={"username": "kh2", "password": PASSWORD})
    assert r.status_code == 200, r.text


def test_gps_rate_limit_blocks_flooding(client, world):
    from logistics_ext.core import ratelimit
    ratelimit.gps_limiter.limit, ratelimit.gps_limiter.window_s = 3, 10.0
    ratelimit.gps_limiter.reset()

    o = client.post(f"{API}/orders", headers=world["kh1"], json=new_order_body()).json()
    client.post(f"{API}/orders/{o['order_id']}/confirm", headers=world["nv1"])
    route = make_route(client, world, [o])
    client.post(f"{API}/routes/{route['route_id']}/start", headers=world["ship1"])

    for i in range(3):
        r = client.post(f"{API}/routes/{route['route_id']}/gps", headers=world["ship1"],
                        json={"lat": 10.78 + i * 0.001, "lng": 106.70})
        assert r.status_code == 200, r.text

    r = client.post(f"{API}/routes/{route['route_id']}/gps", headers=world["ship1"], json={"lat": 10.79, "lng": 106.70})
    assert r.status_code == 429, r.text


# ---------- Idempotency ----------

def test_create_order_idempotency_key_returns_same_order(client, world):
    headers = {**world["kh1"], "Idempotency-Key": "lan-gui-1"}
    r1 = client.post(f"{API}/orders", headers=headers, json=new_order_body())
    assert r1.status_code == 201, r1.text
    o1 = r1.json()

    r2 = client.post(f"{API}/orders", headers=headers, json=new_order_body(name="Hàng khác hẳn"))
    assert r2.status_code == 201, r2.text
    o2 = r2.json()

    assert o1["order_id"] == o2["order_id"]
    all_orders = client.get(f"{API}/orders", headers=world["kh1"]).json()
    assert len(all_orders) == 1  # không tạo thêm đơn thứ hai


def test_create_order_without_idempotency_key_creates_two_orders(client, world):
    r1 = client.post(f"{API}/orders", headers=world["kh1"], json=new_order_body())
    r2 = client.post(f"{API}/orders", headers=world["kh1"], json=new_order_body())
    assert r1.json()["order_id"] != r2.json()["order_id"]


def test_create_order_same_key_different_user_not_treated_as_duplicate(client, world):
    headers1 = {**world["kh1"], "Idempotency-Key": "khoa-chung"}
    headers2 = {**world["kh2"], "Idempotency-Key": "khoa-chung"}
    o1 = client.post(f"{API}/orders", headers=headers1, json=new_order_body()).json()
    o2 = client.post(f"{API}/orders", headers=headers2, json=new_order_body()).json()
    assert o1["order_id"] != o2["order_id"]


def test_gps_idempotency_key_ignores_duplicate_resend(client, world):
    o = client.post(f"{API}/orders", headers=world["kh1"], json=new_order_body()).json()
    client.post(f"{API}/orders/{o['order_id']}/confirm", headers=world["nv1"])
    route = make_route(client, world, [o])
    client.post(f"{API}/routes/{route['route_id']}/start", headers=world["ship1"])

    body = {"lat": 10.78, "lng": 106.70}
    headers = {**world["ship1"], "Idempotency-Key": "gps-lan-1"}
    r1 = client.post(f"{API}/routes/{route['route_id']}/gps", headers=headers, json=body)
    assert r1.status_code == 200 and r1.json().get("duplicate") is not True

    r2 = client.post(f"{API}/routes/{route['route_id']}/gps", headers=headers, json=body)
    assert r2.status_code == 200
    assert r2.json()["duplicate"] is True

    rows = client.get(f"{API}/routes/{route['route_id']}", headers=world["ship1"]).json()
    assert rows is not None  # tuyến vẫn đọc được bình thường sau khi bị bỏ qua lần gửi trùng
