
import pytest

from conftest import PASSWORD, give_vehicle
from operations import API, DEPOT, iso, order, shipper, start, route, login, breakdown, rescue, approve


def test_weight_counts_quantity_everywhere(client, world):
    give_vehicle(client, world, shipper(client, world, "ship1"), "NHO-1", "MOTORBIKE", 25)
    oid = order(client, world, 0.01, kg=10, qty=3)
    r = client.post(f"{API}/routes", headers=world["nv1"],
                    json={"shipper_id": shipper(client, world, "ship1"), "order_ids": [oid], "depot": DEPOT})
    assert r.status_code == 422 and "30 kg" in r.json()["detail"]
    p = client.post(f"{API}/dispatch-decisions", headers=world["nv1"],
                    json={"order_ids": [oid], "depot": DEPOT, "shipper_ids": [shipper(client, world, "ship1")]}).json()
    assert "30 kg" in p["unassigned"][0]["reason"]


def test_change_password_logs_out_other_sessions(client, world):
    url = f"{API}/auth/change-password"
    assert client.post(url, headers=world["kh1"], json={"current_password": "sai-roi-nhe", "new_password": "moi-hoan-toan"}).status_code == 422
    assert client.post(url, headers=world["kh1"], json={"current_password": PASSWORD, "new_password": "12345678"}).status_code == 422
    r = client.post(url, headers=world["kh1"], json={"current_password": PASSWORD, "new_password": "moi-hoan-toan"})
    assert r.status_code == 200
    assert client.get(f"{API}/auth/me", headers=world["kh1"]).status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200
    assert login(client, "kh1", PASSWORD).status_code == 401
    assert login(client, "kh1", "moi-hoan-toan").json()["must_change_password"] is False


def test_admin_resets_password_and_locks(client, world, db):
    uid = db.one("SELECT user_id FROM users WHERE username = 'ship1'")["user_id"]
    assert client.post(f"{API}/users/{uid}/reset-password", headers=world["nv1"]).status_code == 403
    temp = client.post(f"{API}/users/{uid}/reset-password", headers=world["admin"]).json()["temporary_password"]
    assert client.get(f"{API}/auth/me", headers=world["ship1"]).status_code == 401
    assert login(client, "ship1", temp).json()["must_change_password"] is True
    assert client.post(f"{API}/users/{uid}/lock", headers=world["admin"]).status_code == 200
    assert login(client, "ship1", temp).status_code == 403
    me = db.one("SELECT user_id FROM users WHERE username = 'admin1'")["user_id"]
    assert client.post(f"{API}/users/{me}/lock", headers=world["admin"]).status_code == 409
    assert temp not in str(client.get(f"{API}/audit-log", headers=world["admin"]).json())


@pytest.mark.parametrize("address, lat, lng, status", [
    ("1 Võ Văn Ngân, Phường Linh Chiểu, TP Thủ Đức", 10.8506, 106.7719, "ok"),
    ("1 vo van ngan, linh chieu, thu duc", 10.8506, 106.7719, "ok"),
    ("1 Võ Văn Ngân, Phường Linh Chiểu, TP Thủ Đức", 10.7725, 106.698, "mismatch"),
    ("5 Lê Lợi, Phường Sài Gòn, TP.HCM", 10.7769, 106.7009, "ok"),
    ("Quận 1", 10.7769, 106.7009, "ok"), ("P.BN Q.7", 10.7769, 106.7009, "mismatch"),
    ("Nhà màu xanh gần cầu", 10.7769, 106.7009, "unsure"),
    ("Ba Đình, Hà Nội", 21.0333, 105.84, None),
])
def test_address_check(address, lat, lng, status):
    from logistics.features.places.address_check import check
    assert check(address, lat, lng)["status"] == status


def test_mismatched_address_is_accepted_but_flagged(client, world):
    text = "1 Võ Văn Ngân, Phường Linh Chiểu, TP Thủ Đức"
    r = client.post(f"{API}/address-check", headers=world["kh1"], json={"address": text, "points": [DEPOT, {"lat": 10.8506, "lng": 106.7719}]})
    assert [x["status"] for x in r.json()] == ["mismatch", "ok"]
    oid = order(client, world, address=text)
    o = client.get(f"{API}/orders/{oid}", headers=world["nv1"]).json()
    assert o["address_status"] == "mismatch" and "Phường Thủ Đức" in o["address_note"]
    p = client.post(f"{API}/dispatch-decisions", headers=world["nv1"], json={"order_ids": [oid], "depot": DEPOT}).json()
    assert any("Linh Chiểu" in w for w in p["warnings"])
    client.put(f"{API}/orders/{oid}", headers=world["nv1"], json={"lat": 10.8506, "lng": 106.7719})
    assert client.get(f"{API}/orders/{oid}", headers=world["nv1"]).json()["address_status"] == "ok"


def test_idle_shipper_rescues_orders(client, world, db):
    ids = [order(client, world, 0.01 * i, due=120) for i in (1, 2, 3)]
    rid = start(client, world, "ship1", ids)
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": DEPOT["lat"] + 0.004, "lng": DEPOT["lng"], "speed_kmh": 20})
    assert client.post(f"{API}/routes/{rid}/orders/{ids[0]}/deliver", headers=world["ship1"]).status_code == 200
    breakdown(client, world, rid)
    titles = [n["title"] for n in client.get(f"{API}/notifications", headers=world["nv1"]).json()]
    assert "Có phương án cứu đơn" in titles
    p = rescue(client, world, rid).json()
    assert p["chosen"]["mode"] == "idle" and p["chosen"]["shipper_name"] == "SHIP2"
    assert p["pickup"]["lat"] == pytest.approx(DEPOT["lat"] + 0.004)
    assert route(client, world, rid)["status"] == "IN_PROGRESS"

    new = approve(client, world, p).json()["created_routes"][0]
    assert sorted(s["order_id"] for s in new["stops"]) == sorted(ids[1:])
    assert route(client, world, rid)["status"] == "CANCELLED"
    assert approve(client, world, p).status_code == 409
    nid, pid = new["route_id"], new["pickups"][0]["pickup_id"]
    from logistics.features.tracking import eta_gateway as eta_gateway
    trip = eta_gateway.get_trip(new["trip_id"])
    assert [s["order_id"] for s in trip["stops"]][0] == f"LAY-HANG-{pid}"

    assert client.post(f"{API}/routes/{nid}/start", headers=world["ship2"]).status_code == 200
    r = client.post(f"{API}/routes/{nid}/gps", headers=world["ship2"], json={**DEPOT, "speed_kmh": 20})
    assert r.status_code == 200, r.text
    first = new["stops"][0]["order_id"]
    assert client.post(f"{API}/routes/{nid}/orders/{first}/deliver", headers=world["ship2"]).status_code == 409
    assert client.post(f"{API}/routes/{nid}/pickups/{pid}/confirm", headers=world["ship1"]).status_code == 403
    assert client.post(f"{API}/routes/{nid}/pickups/{pid}/confirm", headers=world["ship2"]).status_code == 200
    for s in new["stops"]:
        assert client.post(f"{API}/routes/{nid}/orders/{s['order_id']}/deliver", headers=world["ship2"]).status_code == 200
    assert route(client, world, nid)["status"] == "COMPLETED"
    assert {o["status"] for o in client.get(f"{API}/orders", headers=world["nv1"]).json()} == {"DELIVERED"}


def test_running_shipper_takes_over_and_keeps_own_orders(client, world):
    mine = [order(client, world, -0.01 * i, due=200) for i in (1, 2)]
    lost = [order(client, world, 0.01 * i, due=200) for i in (1, 2)]
    other = start(client, world, "ship2", mine)
    rid = start(client, world, "ship1", lost)
    breakdown(client, world, rid)
    p = rescue(client, world, rid).json()
    assert p["chosen"]["mode"] == "running" and p["chosen"]["route_id"] == other
    assert p["chosen"]["stops"][0]["order_id"] == mine[0]
    got = approve(client, world, p)
    assert got.status_code == 200, got.text
    now = route(client, world, other)
    assert sorted(s["order_id"] for s in now["stops"]) == sorted(mine + lost)
    assert [s["order_code"] for s in now["stops"]] == [s["order_code"] for s in p["chosen"]["stops"]]
    assert all(client.get(f"{API}/orders/{i}", headers=world["nv1"]).json()["status"] == "IN_DELIVERY" for i in lost)
    from logistics.features.tracking import eta_gateway as eta_gateway
    seq = [s["order_id"] for s in eta_gateway.get_trip(now["trip_id"])["stops"]]
    codes = {s["order_id"]: s["order_code"] for s in now["stops"]}
    assert seq.index(f"LAY-HANG-{now['pickups'][0]['pickup_id']}") < min(seq.index(codes[i]) for i in lost)


def test_rescue_respects_load_and_staleness(client, world):
    give_vehicle(client, world, shipper(client, world, "ship2"), "NHO-2", "MOTORBIKE", 5)
    ids = [order(client, world, 0.01 * i, kg=6) for i in (1, 2)]
    rid = start(client, world, "ship1", ids)
    r = rescue(client, world, rid)
    assert r.status_code == 409 and "Không đủ tải" in r.json()["detail"]
    give_vehicle(client, world, shipper(client, world, "ship2"), "LON-2", "VAN", 50)
    p = rescue(client, world, rid).json()
    client.post(f"{API}/routes/{rid}/orders/{ids[0]}/deliver", headers=world["ship1"])
    assert approve(client, world, p).status_code == 409
    assert route(client, world, rid)["status"] == "IN_PROGRESS"
    assert approve(client, world, rescue(client, world, rid).json()).status_code == 200


def test_delivery_code(client, world, monkeypatch):
    from logistics.core import config
    from logistics.core.ratelimit import code_limiter
    monkeypatch.setattr(config, "DELIVERY_CODE", True)
    code_limiter.reset()
    a, b = order(client, world, 0.01), order(client, world, 0.02)
    code = client.get(f"{API}/orders/{a}", headers=world["kh1"]).json()["delivery_code"]
    assert len(code) == 4 and code.isdigit()
    rid = start(client, world, "ship1", [a, b])
    for who in ("ship1", "nv1"):
        assert "delivery_code" not in client.get(f"{API}/orders/{a}", headers=world[who]).json()
        assert code not in str(client.get(f"{API}/routes/{rid}", headers=world[who]).json()["stops"])
    assert any(code in n["message"] for n in client.get(f"{API}/notifications", headers=world["kh1"]).json())
    url = f"{API}/routes/{rid}/orders/{{}}/deliver"
    assert client.post(url.format(a), headers=world["ship1"]).status_code == 422
    wrong = "0000" if code != "0000" else "1111"
    assert client.post(url.format(a), headers=world["ship1"], json={"code": wrong}).status_code == 422
    assert client.post(url.format(a), headers=world["ship1"], json={"code": code}).status_code == 200
    for _ in range(5):
        client.post(url.format(b), headers=world["ship1"], json={"code": "x"})
    assert client.post(url.format(b), headers=world["ship1"], json={"code": "x"}).status_code == 429
    assert client.post(url.format(b), headers=world["ship1"], json={"no_code_reason": "Khách gửi bảo vệ"}).status_code == 200
    assert "bảo vệ" in client.get(f"{API}/orders/{b}", headers=world["nv1"]).json()["progress"][-1]["note"]


def test_delay_causes_split_the_exact_lateness(client, world, db):
    a, b, c = (order(client, world, 0.01 * i, due=60) for i in (1, 2, 3))
    rid = start(client, world, "ship1", [a, b, c])
    db.execute("UPDATE routes SET created_at = ?, started_at = ? WHERE route_id = ?", (iso(-100), iso(-90), rid))
    db.execute("UPDATE delivery_progress SET created_at = ? WHERE status = 'ASSIGNED'", (iso(-100),))
    db.execute("UPDATE route_stops SET status='COMPLETED', arrived_at=?, completed_at=? WHERE order_id=?", (iso(-80), iso(-58), a))
    db.execute("UPDATE route_stops SET status='COMPLETED', arrived_at=?, completed_at=? WHERE order_id=?", (iso(-41), iso(-39), b))
    db.execute("INSERT INTO eta_logs(route_id, order_id, eta_min, delay_risk, recorded_at) VALUES (?,?,?,?,?)", (rid, b, 10, "late", iso(-58)))
    db.execute("UPDATE orders SET deadline = ? WHERE order_id = ?", (iso(-79), b))
    r = client.get(f"{API}/reports/delay-causes", headers=world["nv1"]).json()
    assert r["late_orders"] == 1
    got = r["orders"][0]
    assert got["late_min"] == pytest.approx(40, abs=0.1) and sum(got["parts"].values()) == pytest.approx(got["late_min"], abs=0.2)
    assert got["parts"] == {"start": pytest.approx(10, abs=.1), "dwell": pytest.approx(20, abs=.1), "travel": pytest.approx(7, abs=.1),
                            "plan": pytest.approx(3, abs=.2)}
    assert got["main"] == "dwell"
    assert client.get(f"{API}/reports/delay-causes", headers=world["ship1"]).status_code == 403


def test_cost_only_when_rates_are_entered(client, world):
    ids = [order(client, world, 0.01), order(client, world, 0.02)]
    body = {"order_ids": ids, "depot": DEPOT}
    p = client.post(f"{API}/dispatch-decisions", headers=world["nv1"], json=body).json()
    assert p["summary"]["cost_vnd"] is None and any("đơn giá" in w for w in p["warnings"])
    assert client.put(f"{API}/cost-rates", headers=world["ship1"], json={"vehicle_type": "VAN", "per_km": 1, "per_hour": 1}).status_code == 403
    client.put(f"{API}/cost-rates", headers=world["nv1"], json={"vehicle_type": "VAN", "per_km": 5000, "per_hour": 60000})
    p = client.post(f"{API}/dispatch-decisions", headers=world["nv1"], json=body).json()
    assert p["summary"]["cost_vnd"] == pytest.approx(sum(r["cost_vnd"] for r in p["routes"]))
    assert p["summary"]["cost_vnd"] > 5000


def test_several_depots(client, world):
    ids = [order(client, world, 0.001), order(client, world, 0.10, address="Củ Chi"), order(client, world, 0.101, address="Củ Chi")]
    assert client.post(f"{API}/dispatch-decisions", headers=world["nv1"], json={"order_ids": ids}).status_code == 422
    d = [client.post(f"{API}/depots", headers=world["nv1"], json={"name": n, "lat": DEPOT["lat"] + k, "lng": DEPOT["lng"]}).json()
         for n, k in (("Kho Q1", 0.0), ("Kho Bắc", 0.10))]
    v = next(v for v in client.get(f"{API}/vehicles", headers=world["nv1"]).json()
             if v["assigned_shipper_id"] == shipper(client, world, "ship2"))
    assert client.put(f"{API}/vehicles/{v['vehicle_id']}/depot", headers=world["nv1"], json={"depot_id": d[1]["depot_id"]}).status_code == 200
    p = client.post(f"{API}/dispatch-decisions", headers=world["nv1"], json={"order_ids": ids}).json()
    by = {r["depot_name"]: r for r in p["routes"]}
    assert [s["order_id"] for s in by["Kho Q1"]["stops"]] == ids[:1]
    assert sorted(s["order_id"] for s in by["Kho Bắc"]["stops"]) == ids[1:] and by["Kho Bắc"]["shipper_name"] == "SHIP2"
    routes = client.post(f"{API}/dispatch-decisions/{p['decision_id']}/approve", headers=world["nv1"]).json()["created_routes"]
    assert sorted(round(r["depot_lat"], 4) for r in routes) == [10.7769, 10.8769]
    assert client.delete(f"{API}/depots/{d[1]['depot_id']}", headers=world["nv1"]).status_code == 204
    assert client.get(f"{API}/vehicles/{v['vehicle_id']}", headers=world["nv1"]).json()["depot_id"] is None


def test_motorbike_uses_its_own_osrm(monkeypatch):
    from logistics.features.tracking import eta_gateway as eta_gateway  # noqa: F401
    from logistics.features.routing.osrm_config import osrm_base_url, vehicle_routing
    car = osrm_base_url()
    with vehicle_routing("MOTORBIKE"):
        assert osrm_base_url() == car
        monkeypatch.setenv("OSRM_MOTORBIKE_URL", "http://bike:5001/")
        assert osrm_base_url() == "http://bike:5001"
    with vehicle_routing("VAN"):
        assert osrm_base_url() == car
    assert osrm_base_url() == car


def test_planner_gives_motorbikes_their_own_roads(client, world, monkeypatch):
    from logistics.features.dispatch import vrp_service
    monkeypatch.setenv("OSRM_MOTORBIKE_URL", "http://bike:5001")
    give_vehicle(client, world, shipper(client, world, "ship1"), "XM-1", "MOTORBIKE", 500)
    give_vehicle(client, world, shipper(client, world, "ship2"), "VAN-2", "VAN", 500)
    asked = []

    def fake(depot, points, now, vehicle_type=None):
        asked.append(vehicle_type)
        leg = 600.0 if vehicle_type == "MOTORBIKE" else 1200.0
        n = len(points) + 1
        t = [[0.0 if i == j else leg for j in range(n)] for i in range(n)]
        return t, t, "OSRM", 1.0
    monkeypatch.setattr(vrp_service, "timed_matrices", fake)
    ids = [order(client, world, 0.01 * i, due=60) for i in (1, 2)]
    p = client.post(f"{API}/dispatch-decisions", headers=world["nv1"], json={"order_ids": ids, "depot": DEPOT}).json()
    assert sorted(asked, key=str) == ["MOTORBIKE", None]
    assert [r["vehicle_type"] for r in p["routes"]] == ["MOTORBIKE"] and p["summary"]["travel_min"] == 20.0


def test_rescue_takes_what_fits_and_leaves_the_rest_for_a_second_rescuer(client, world):
    give_vehicle(client, world, shipper(client, world, "ship2"), "NHO-3", "MOTORBIKE", 5)
    ids = [order(client, world, 0.01 * i, kg=4, due=60 * i) for i in (1, 2)]
    rid = start(client, world, "ship1", ids)
    p = rescue(client, world, rid)
    assert p.status_code == 201, p.text
    p = p.json()
    assert [s["order_id"] for s in p["chosen"]["stops"]] == ids[:1]
    assert p["summary"]["orders"] == 1 and len(p["left_behind"]) == 1
    new = approve(client, world, p).json()["created_routes"][0]
    assert [s["order_id"] for s in new["stops"]] == ids[:1]
    old = route(client, world, rid)
    assert old["status"] == "IN_PROGRESS"
    assert {s["order_id"]: s["status"] for s in old["stops"]} == {ids[0]: "CANCELLED", ids[1]: "PENDING"}
    assert client.get(f"{API}/orders/{ids[1]}", headers=world["nv1"]).json()["status"] == "IN_DELIVERY"


def test_order_too_heavy_for_everyone_is_still_refused(client, world):
    give_vehicle(client, world, shipper(client, world, "ship2"), "NHO-4", "MOTORBIKE", 5)
    rid = start(client, world, "ship1", [order(client, world, 0.01, kg=9)])
    r = rescue(client, world, rid)
    assert r.status_code == 409 and "Không đủ tải" in r.json()["detail"]


def test_temporary_password_only_allows_changing_it(client, world, db):
    uid = db.one("SELECT user_id FROM users WHERE username = 'kh1'")["user_id"]
    temp = client.post(f"{API}/users/{uid}/reset-password", headers=world["admin"]).json()["temporary_password"]
    session = login(client, "kh1", temp).json()
    assert session["temporary_password"] is True
    h = {"Authorization": f"Bearer {session['token']}"}
    assert client.get(f"{API}/auth/me", headers=h).status_code == 200
    r = client.get(f"{API}/orders", headers=h)
    assert r.status_code == 403 and "đổi mật khẩu" in r.json()["detail"]
    assert client.post("/api/v1/trips", headers=h, json={}).status_code == 403
    r = client.post(f"{API}/auth/change-password", headers=h, json={"current_password": temp, "new_password": "cua-rieng-toi"})
    assert client.get(f"{API}/orders", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200


def test_customer_is_told_once_when_their_order_will_be_late(client, world, db):
    from logistics.features.tracking.alerts_service import update_alert
    oid = order(client, world, 0.01, due=30)
    rid = start(client, world, "ship1", [oid])
    o = db.one("SELECT * FROM orders WHERE order_id = ?", (oid,))
    told = lambda: [n for n in client.get(f"{API}/notifications", headers=world["kh1"]).json() if n["type"] == "LATE_NOTICE"]  # noqa: E731
    with db.tx():
        update_alert(db, rid, o, 26, iso(), "at_risk")
    assert told() == []
    with db.tx():
        update_alert(db, rid, o, 45, iso(), "late")
        update_alert(db, rid, o, 26, iso(), "at_risk")
        update_alert(db, rid, o, 50, iso(), "late")
    assert len(told()) == 1 and "muộn" in told()[0]["message"]


def test_geocode_is_rate_limited_per_client(client, world, monkeypatch):
    from logistics.core.ratelimit import geocode_limiter
    monkeypatch.setattr(geocode_limiter, "limit", 2)
    codes = [client.get("/api/v1/geocode/search", params={"q": ""}).status_code for _ in range(3)]
    assert codes[0] == codes[1] != 429 and codes[2] == 429


@pytest.mark.parametrize("address, lat, lng, status", [
    ("Phường Phú Cường, Thủ Dầu Một, Bình Dương", 10.9805, 106.6519, "ok"),
    ("Phường 1, TP Vũng Tàu", 10.3460, 107.0843, "ok"),
    ("Phường 1, TP Vũng Tàu", 10.9805, 106.6519, "mismatch"),
])
def test_address_check_covers_the_merged_provinces(address, lat, lng, status):
    from logistics.features.places.address_check import check
    assert check(address, lat, lng)["status"] == status
