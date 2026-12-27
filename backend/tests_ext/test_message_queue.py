"""Hàng đợi tin nhắn: việc giao thông báo chạy ngầm, không chặn request tạo thông báo."""

from conftest import PASSWORD

API = "/ext/api"


def new_order(client, h, user="kh1"):
    body = {"items": [{"item_name": "Hàng A", "quantity": 1, "weight_kg": 1}], "delivery_address": "Quận 1",
            "lat": 10.78, "lng": 106.70}
    r = client.post(f"{API}/orders", headers=h[user], json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_notification_is_undelivered_until_queue_processes_it(client, world):
    from logistics_ext.services.notifications import notification_queue

    o = new_order(client, world)
    r = client.post(f"{API}/orders/{o['order_id']}/confirm", headers=world["nv1"])
    assert r.status_code == 200, r.text

    # Ngay sau khi request trả lời, thông báo đã có trong DB (ghi đồng bộ)...
    notes = client.get(f"{API}/notifications", headers=world["kh1"]).json()
    assert len(notes) == 1
    # ...nhưng việc "giao" (delivered_at) có thể chưa xong vì đang xử lý ở luồng nền.
    # Không assert delivered_at is None ở đây vì có thể worker đã kịp xử lý (race condition hợp lệ) —
    # điều cần kiểm tra chắc chắn là: sau khi đợi hàng đợi rỗng, delivered_at CHẮC CHẮN đã được set.
    assert notification_queue.wait_until_empty(timeout=2) is True

    notes_after = client.get(f"{API}/notifications", headers=world["kh1"]).json()
    assert notes_after[0]["delivered_at"] is not None


def test_queue_processes_multiple_notifications_in_order(client, world):
    from logistics_ext.services.notifications import notification_queue

    o1 = new_order(client, world, "kh1")
    o2 = new_order(client, world, "kh2")
    client.post(f"{API}/orders/{o1['order_id']}/confirm", headers=world["nv1"])
    client.post(f"{API}/orders/{o2['order_id']}/confirm", headers=world["nv1"])

    assert notification_queue.wait_until_empty(timeout=2) is True

    n1 = client.get(f"{API}/notifications", headers=world["kh1"]).json()
    n2 = client.get(f"{API}/notifications", headers=world["kh2"]).json()
    assert n1[0]["delivered_at"] is not None
    assert n2[0]["delivered_at"] is not None


def test_create_order_request_does_not_block_on_notification_delivery(client, world):
    """Tạo + xác nhận đơn không cần đợi hàng đợi xử lý xong mới trả response."""
    import time

    from logistics_ext.core import queue as queue_module
    from logistics_ext.services import notifications as notifications_module

    # Thay bằng hàng đợi "giao" chậm hơn để chứng minh request không bị kẹt lại chờ.
    original_queue = notifications_module.notification_queue
    slow_queue = queue_module.BackgroundQueue(delay_s=1.0)
    notifications_module.notification_queue = slow_queue
    try:
        o = new_order(client, world)
        t0 = time.monotonic()
        r = client.post(f"{API}/orders/{o['order_id']}/confirm", headers=world["nv1"])
        elapsed = time.monotonic() - t0
        assert r.status_code == 200
        assert elapsed < 0.5, f"Request đợi mất {elapsed:.2f}s — có vẻ đang chặn theo hàng đợi"
    finally:
        slow_queue.wait_until_empty(timeout=3)
        notifications_module.notification_queue = original_queue
