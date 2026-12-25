import time
from concurrent.futures import ThreadPoolExecutor

from instant_orders import API, DROP, PICK


def test_same_key_at_the_same_time_makes_one_order(client, world, db, monkeypatch):
    from logistics.features.orders import orders_service
    real = orders_service.create_order

    def slow(*a, **k):
        time.sleep(0.2)
        return real(*a, **k)
    monkeypatch.setattr(orders_service, "create_order", slow)
    body = {"items": [{"item_name": "Hàng"}], "pickup_address": "Chợ Bến Thành", "pickup_lat": PICK["lat"], "pickup_lng": PICK["lng"],
            "delivery_address": "Quận 3", **DROP}
    send = lambda _: client.post(f"{API}/orders", headers={**world["kh1"], "Idempotency-Key": "k-1"}, json=body)  # noqa: E731
    with ThreadPoolExecutor(2) as pool:
        got = list(pool.map(send, range(2)))
    assert [r.status_code for r in got] == [201, 201]
    assert got[0].json()["order_id"] == got[1].json()["order_id"]
    assert db.one("SELECT COUNT(*) AS n FROM orders")["n"] == 1
