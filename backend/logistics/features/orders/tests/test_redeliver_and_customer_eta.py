from datetime import timedelta

from logistics.features.tracking import eta_gateway as legacy
from delivery_flow import API, confirmed, iso, make_route, notes


def _started(client, world, orders):
    rid = make_route(client, world, orders)["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    return rid


def _fail(client, world, rid, oid, **body):
    return client.post(f"{API}/routes/{rid}/orders/{oid}/fail", headers=world["ship1"], json=body)


def _order(client, world, oid, who="nv1"):
    return client.get(f"{API}/orders/{oid}", headers=world[who]).json()


def _failed_order(client, world, **body):
    a = confirmed(client, world, lat=10.7800, lng=106.7020)
    rid = _started(client, world, [a])
    r = _fail(client, world, rid, a["order_id"], **body)
    assert r.status_code == 200, r.text
    return a


def test_fail_with_reason_code_and_note_is_stored_in_history(client, world):
    a = _failed_order(client, world, reason_code="CUSTOMER_UNAVAILABLE", reason="gọi 3 lần không bắt máy")
    last = _order(client, world, a["order_id"])["progress"][-1]
    assert last["status"] == "FAILED" and last["reason_code"] == "CUSTOMER_UNAVAILABLE"
    assert "Khách vắng" in last["note"] and "gọi 3 lần" in last["note"]
    assert any("Khách vắng" in n["message"] for n in notes(client, world, "kh1"))


def test_fail_legacy_free_text_still_works(client, world):
    a = _failed_order(client, world, reason="Khách vắng")
    last = _order(client, world, a["order_id"])["progress"][-1]
    assert last["status"] == "FAILED" and last["note"] == "Khách vắng" and last["reason_code"] is None


def test_fail_reason_validation(client, world):
    a = confirmed(client, world, lat=10.7800, lng=106.7020)
    rid = _started(client, world, [a])
    oid = a["order_id"]
    assert _fail(client, world, rid, oid).status_code == 422
    assert _fail(client, world, rid, oid, reason_code="KHONG_CO").status_code == 422
    assert _fail(client, world, rid, oid, reason_code="OTHER").status_code == 422
    assert _fail(client, world, rid, oid, reason_code="WRONG_ADDRESS").status_code == 200


def test_redeliver_state_machine(client, world):
    a = _failed_order(client, world, reason_code="REFUSED")
    oid = a["order_id"]
    assert client.post(f"{API}/orders/{oid}/redeliver", headers=world["kh1"]).status_code == 403
    assert client.post(f"{API}/orders/{oid}/redeliver", headers=world["ship1"]).status_code == 403
    assert client.post(f"{API}/orders/{oid}/confirm", headers=world["nv1"]).status_code == 409
    r = client.post(f"{API}/orders/{oid}/redeliver", headers=world["nv1"], json={"reason": "khách hẹn lại"})
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["status"] == "CONFIRMED"
    assert [p["status"] for p in o["progress"]][-2:] == ["FAILED", "CONFIRMED"]
    assert o["progress"][-2]["reason_code"] == "REFUSED" and "khách hẹn lại" in o["progress"][-1]["note"]
    assert any(e["action"] == "ORDER_REDELIVER" and e["entity_id"] == oid
               for e in client.get(f"{API}/audit-log", headers=world["admin"]).json())
    assert any("giao lại" in n["title"].lower() for n in notes(client, world, "kh1"))
    assert client.post(f"{API}/orders/{oid}/redeliver", headers=world["nv1"]).status_code == 409
    other = confirmed(client, world, user="kh2", lat=10.7810, lng=106.7030)
    assert client.post(f"{API}/orders/{other['order_id']}/redeliver", headers=world["nv1"]).status_code == 409


def test_redelivered_order_can_be_routed_and_delivered(client, world):
    a = _failed_order(client, world, reason_code="WRONG_ADDRESS")
    oid = a["order_id"]
    assert client.post(f"{API}/orders/{oid}/redeliver", headers=world["nv1"]).status_code == 200
    rid = _started(client, world, [_order(client, world, oid)])
    assert _order(client, world, oid)["status"] == "IN_DELIVERY"
    assert client.post(f"{API}/routes/{rid}/orders/{oid}/deliver", headers=world["ship1"]).status_code == 200
    o = _order(client, world, oid)
    assert o["status"] == "DELIVERED" and o["route"]["route_id"] == rid
    assert [p["status"] for p in o["progress"]].count("FAILED") == 1


def test_customer_eta_comes_from_live_stop_etas(client, world):
    a = confirmed(client, world, lat=10.7900, lng=106.7100)
    b = confirmed(client, world, user="kh2", lat=10.7950, lng=106.7150)
    rid = _started(client, world, [a, b])
    mine = _order(client, world, a["order_id"], "kh1")
    assert mine["eta"] is None and "GPS" in mine["eta_reason"]
    r = client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"],
                    json={"lat": 10.7769, "lng": 106.7009, "speed_kmh": 30, "timestamp": iso(-10)})
    assert r.status_code == 200, r.text
    live = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["live"]
    for code, who, oid in ((a["order_code"], "kh1", a["order_id"]), (b["order_code"], "kh2", b["order_id"])):
        src = next(e for e in live["stop_etas"] if e["order_id"] == code)
        o = _order(client, world, oid, who)
        assert o["eta_reason"] is None
        assert o["eta"]["eta_min"] == src["eta_min"] and o["eta"]["delay_risk"] == src["delay_risk"]
        assert o["eta"]["distance_km"] == src["distance_km"]
        expect = legacy.parse_timestamp(live["last_timestamp"]) + timedelta(minutes=src["eta_min"])
        assert abs((legacy.parse_timestamp(o["eta"]["predicted_arrival"]) - expect).total_seconds()) < 1
    assert client.get(f"{API}/orders/{b['order_id']}", headers=world["kh1"]).status_code == 403


def test_customer_eta_null_when_not_in_delivery_or_stale(client, world):
    a = confirmed(client, world, lat=10.7900, lng=106.7100)
    o = _order(client, world, a["order_id"], "kh1")
    assert o["status"] == "CONFIRMED" and o["eta"] is None and o["eta_reason"]
    b = confirmed(client, world, user="kh2", lat=10.7950, lng=106.7150)
    rid = _started(client, world, [a, b])
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"],
                json={"lat": 10.7769, "lng": 106.7009, "speed_kmh": 30, "timestamp": iso(-20)})
    assert _order(client, world, b["order_id"], "kh2")["eta"] is not None
    assert _fail(client, world, rid, a["order_id"], reason_code="REFUSED").status_code == 200
    o = _order(client, world, b["order_id"], "kh2")
    assert o["status"] == "IN_DELIVERY" and o["eta"] is None and "tính lại" in o["eta_reason"]
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"],
                json={"lat": 10.7770, "lng": 106.7010, "speed_kmh": 30, "timestamp": iso(-5)})
    assert _order(client, world, b["order_id"], "kh2")["eta"] is not None
    failed = _order(client, world, a["order_id"], "kh1")
    assert failed["status"] == "FAILED" and failed["eta"] is None


def test_redelivered_order_cannot_rejoin_same_route(client, world):
    a = confirmed(client, world, lat=10.7800, lng=106.7020)
    b = confirmed(client, world, user="kh2", lat=10.7900, lng=106.7000)
    rid = _started(client, world, [a, b])
    assert _fail(client, world, rid, a["order_id"], reason_code="REFUSED").status_code == 200
    assert client.post(f"{API}/orders/{a['order_id']}/redeliver", headers=world["nv1"]).status_code == 200
    r = client.post(f"{API}/routes/{rid}/orders", headers=world["nv1"], json={"order_id": a["order_id"]})
    assert r.status_code == 409 and "tuyến khác" in r.json()["detail"]
    assert _order(client, world, a["order_id"])["status"] == "CONFIRMED"
    r = client.post(f"{API}/routes/{rid}/simulate/apply", headers=world["nv1"],
                    json={"scenario": "add_order", "add_order_id": a["order_id"]})
    assert r.status_code == 409 and "tuyến khác" in r.json()["detail"]
