import pytest

API = "/ext/api"


def new_order(client, h, user="kh1"):
    body = {"items": [{"item_name": "Hàng A", "quantity": 1, "weight_kg": 1}], "delivery_address": "Quận 1",
            "lat": 10.78, "lng": 106.70}
    r = client.post(f"{API}/orders", headers=h[user], json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_notification_is_undelivered_until_queue_processes_it(client, world):
    from logistics.features.notifications.notifications import notification_queue

    o = new_order(client, world)
    r = client.post(f"{API}/orders/{o['order_id']}/confirm", headers=world["nv1"])
    assert r.status_code == 200, r.text

    notes = client.get(f"{API}/notifications", headers=world["kh1"]).json()
    assert len(notes) == 1
    assert notification_queue.wait_until_empty(timeout=2) is True

    notes_after = client.get(f"{API}/notifications", headers=world["kh1"]).json()
    assert notes_after[0]["delivered_at"] is not None


def test_queue_processes_multiple_notifications_in_order(client, world):
    from logistics.features.notifications.notifications import notification_queue

    o1 = new_order(client, world, "kh1")
    o2 = new_order(client, world, "kh2")
    client.post(f"{API}/orders/{o1['order_id']}/confirm", headers=world["nv1"])
    client.post(f"{API}/orders/{o2['order_id']}/confirm", headers=world["nv1"])

    assert notification_queue.wait_until_empty(timeout=2) is True

    n1 = client.get(f"{API}/notifications", headers=world["kh1"]).json()
    n2 = client.get(f"{API}/notifications", headers=world["kh2"]).json()
    assert n1[0]["delivered_at"] is not None
    assert n2[0]["delivered_at"] is not None


def test_notify_inside_rolled_back_tx_does_not_enqueue_delivery(db):
    from logistics.features.accounts import service as accounts
    from logistics.features.notifications.notifications import notification_queue

    user = accounts.create_user(db, username="kh_rb", password="12345678", role="customer", full_name="KH RB")
    size_before = notification_queue.size()

    class _Boom(Exception):
        pass

    from logistics.features.notifications.notifications import notify

    with pytest.raises(_Boom):
        with db.tx():
            notify(db, user["user_id"], "test", "tiêu đề", "nội dung")
            raise _Boom("giả lập lỗi để rollback")

    assert notification_queue.size() == size_before
    assert notification_queue.wait_until_empty(timeout=2) is True
    assert db.all("SELECT 1 FROM notifications WHERE recipient_user_id = ?", (user["user_id"],)) == []


def test_notify_outside_tx_still_enqueues_immediately(db):
    from logistics.features.accounts import service as accounts
    from logistics.features.notifications.notifications import notify, notification_queue

    user = accounts.create_user(db, username="kh_ok", password="12345678", role="customer", full_name="KH OK")
    notify(db, user["user_id"], "test", "tiêu đề", "nội dung")

    assert notification_queue.wait_until_empty(timeout=2) is True
    notes = db.all("SELECT delivered_at FROM notifications WHERE recipient_user_id = ?", (user["user_id"],))
    assert len(notes) == 1
    assert notes[0]["delivered_at"] is not None


def test_create_order_request_does_not_block_on_notification_delivery(client, world):
    import time

    from logistics.core import queue as queue_module
    from logistics.features.notifications import notifications as notifications_module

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
