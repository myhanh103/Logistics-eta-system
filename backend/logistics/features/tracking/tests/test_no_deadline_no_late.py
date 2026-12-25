from datetime import datetime, timedelta, timezone

from instant_orders import API, notes, place

FAR = {"lat": 10.95, "lng": 106.82}


def _drive(client, h, o):
    who = h[o["shipper"]["full_name"].lower()]
    rid = o["route"]["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=who)
    pid = client.get(f"{API}/routes/{rid}", headers=who).json()["pickups"][0]["pickup_id"]
    client.post(f"{API}/routes/{rid}/pickups/{pid}/confirm", headers=who)
    r = client.post(f"{API}/routes/{rid}/gps", headers=who, json={"lat": 10.7769, "lng": 106.7009})
    assert r.status_code == 200, r.text
    return r.json()


def test_no_deadline_is_never_late(client, world, db):
    o = place(client, world, **FAR)
    sent = _drive(client, world, o)
    assert sent["updated_eta_min"] > 30 and sent["delay_risk"] == "on_time"
    live = sent["route"]["live"]
    assert live["delay_risk"] == "on_time" and {e["delay_risk"] for e in live["stop_etas"]} == {"on_time"}
    assert client.get(f"{API}/alerts", headers=world["nv1"]).json() == []
    assert client.get(f"{API}/orders/{o['order_id']}", headers=world["kh1"]).json()["eta"]["delay_risk"] == "on_time"
    status = client.get(f"/api/v1/trips/{sent['route']['trip_id']}/status", headers=world["nv1"]).json()
    assert status["delay_risk"] == "on_time"
    assert not [n for who in ("kh1", "nv1") for n in notes(client, world, who) if n["type"] in ("LATE_NOTICE", "DELAY_ALERT")]


def test_a_real_deadline_still_warns(client, world):
    soon = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    sent = _drive(client, world, place(client, world, deadline=soon, **FAR))
    assert sent["route"]["live"]["delay_risk"] == "late"
    assert any(n["type"] == "LATE_NOTICE" for n in notes(client, world, "kh1"))


def test_old_alert_without_a_deadline_is_closed(client, world, db):
    o = place(client, world, **FAR)
    db.execute("INSERT INTO delay_alerts(route_id, order_id, level, eta_min, created_at) VALUES (?,?,'late',40,'2026-12-22T00:00:00+00:00')",
               (o["route"]["route_id"], o["order_id"]))
    _drive(client, world, o)
    assert client.get(f"{API}/alerts", headers=world["nv1"]).json() == []
