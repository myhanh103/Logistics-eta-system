import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from conftest import give_vehicle

from logistics.core.db import ExtDB, get_db
from logistics.features.dispatch import dispatch_planner as dp
from logistics.features.orders.windows import with_waits

API = "/ext/api"
DEPOT = {"lat": 10.7769, "lng": 106.7009}
HOUR = 3600.0


def at(minutes):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def order(client, h, dlat=0.01, kg=1.0, **window):
    r = client.post(f"{API}/orders", headers=h["kh1"], json={
        "items": [{"item_name": "Hàng", "quantity": 1, "weight_kg": kg}], "delivery_address": "Quận 1",
        "lat": DEPOT["lat"] + dlat, "lng": DEPOT["lng"], **window})
    assert r.status_code == 201, r.text
    oid = r.json()["order_id"]
    assert client.post(f"{API}/orders/{oid}/confirm", headers=h["nv1"]).status_code == 200
    return oid


def propose(client, h, ids, **extra):
    r = client.post(f"{API}/dispatch-decisions", headers=h["nv1"], json={"order_ids": ids, "depot": DEPOT, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def approve(client, h, p):
    r = client.post(f"{API}/dispatch-decisions/{p['decision_id']}/approve", headers=h["nv1"])
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def one_small_bike(client, world):
    me, *others = client.get(f"{API}/shippers", headers=world["nv1"]).json()
    give_vehicle(client, world, me["shipper_id"], "59-NHO", "MOTORBIKE", 10)
    for s in others:
        client.post(f"{API}/shippers/{s['shipper_id']}/lock", headers=world["nv1"])
    name = get_db().one("SELECT u.username FROM users u JOIN shippers s ON s.user_id = u.user_id WHERE s.shipper_id = ?",
                        (me["shipper_id"],))["username"]
    return me["shipper_id"], world[name]


def test_planner_visits_the_open_customer_first_instead_of_waiting():
    t = [[0, 300, 600], [300, 0, 300], [600, 300, 0]]
    near_but_later = [dp.Job(ready_s=2 * HOUR, due_s=4 * HOUR), dp.Job(due_s=1 * HOUR)]
    assert dp.solve(t, near_but_later, [dp.Truck()], max_stops=5)[0] == [[2, 1]]


def test_waiting_counts_in_later_arrivals_and_lateness():
    t = [[0, 60, 60], [60, 0, 60], [60, 60, 0]]
    m = dp.route_metrics(t, [dp.Job(ready_s=1000, service_s=100), dp.Job(due_s=1100)], [1, 2])
    assert m["wait_s"] == 940 and m["arrive_s"] == [60, 1160] and m["late_count"] == 1
    assert m["travel_s"] == 120


def test_no_route_ends_after_the_shift_including_the_way_back():
    t = [[0, 1800, 1800], [1800, 0, 1800], [1800, 1800, 0]]
    jobs = [dp.Job(), dp.Job()]
    assert dp.solve(t, jobs, [dp.Truck(max_s=1.5 * HOUR)], max_stops=5)[1] == []
    routes, dropped = dp.solve(t, jobs, [dp.Truck(max_s=1.2 * HOUR)], max_stops=5)
    assert len(routes[0]) == 1 and len(dropped) == 1


def test_orders_with_a_deadline_get_the_seat_when_not_all_fit():
    t = [[0, 100, 500], [100, 0, 500], [500, 500, 0]]
    routes, dropped = dp.solve(t, [dp.Job(5), dp.Job(5, due_s=3000)], [dp.Truck(5)], max_stops=5)
    assert routes == [[2]] and dropped == [1]


def test_order_window_is_saved_and_must_make_sense(client, world):
    body = {"items": [{"item_name": "Hàng"}], "delivery_address": "Quận 1", **DEPOT}
    bad = client.post(f"{API}/orders", headers=world["kh1"], json={**body, "ready_at": at(120), "deadline": at(60)})
    assert bad.status_code == 422 and "trước" in bad.json()["detail"]
    ready, due = at(60), at(120)
    o = client.post(f"{API}/orders", headers=world["kh1"], json={**body, "ready_at": ready, "deadline": due}).json()
    assert (o["ready_at"], o["deadline"]) == (ready, due)
    assert client.put(f"{API}/orders/{o['order_id']}", headers=world["kh1"], json={"ready_at": at(180)}).status_code == 422
    assert client.post(f"{API}/orders", headers=world["kh1"], json=body).json()["ready_at"] is None


def test_proposal_shows_the_wait(client, world):
    p = propose(client, world, [order(client, world, ready_at=at(60), deadline=at(180))])
    stop = p["routes"][0]["stops"][0]
    assert stop["ready_at"] and 50 <= stop["wait_min"] <= 60 and not stop["late"]
    assert any("chờ" in r.lower() for r in p["routes"][0]["reasons"])


def test_single_route_optimizer_respects_windows(client, world):
    near_later, far_now = order(client, world, 0.01, ready_at=at(120), deadline=at(240)), order(client, world, 0.02, deadline=at(60))
    r = client.post(f"{API}/routes", headers=world["nv1"], json={
        "shipper_id": client.get(f"{API}/shippers", headers=world["nv1"]).json()[0]["shipper_id"],
        "order_ids": [near_later, far_now], "depot": DEPOT, "optimize": True})
    assert r.status_code == 201, r.text
    assert [s["order_id"] for s in r.json()["stops"]] == [far_now, near_later]


def test_wait_pushes_back_only_the_stops_after_it():
    now = datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc)
    stops = [{"order_code": "A", "ready_at": "2026-12-22T01:30:00+00:00", "deadline": None, "status": "PENDING", "arrived_at": None},
             {"order_code": "B", "ready_at": None, "deadline": "2026-12-22T01:40:00+00:00", "status": "PENDING", "arrived_at": None}]
    etas = [{"order_id": "A", "eta_min": 10.0, "delay_risk": "on_time"}, {"order_id": "B", "eta_min": 25.0, "delay_risk": "on_time"}]
    out = with_waits(etas, stops, now)
    assert [e["eta_min"] for e in out] == [10.0, 45.0]
    assert out[0]["wait_min"] == 20.0 and out[1]["delay_risk"] == "late"
    assert etas[1]["eta_min"] == 25.0
    stops[0]["arrived_at"] = "2026-12-22T01:00:00+00:00"
    assert with_waits(etas[1:], stops, now)[0]["eta_min"] == 55.0
    stops[0]["status"] = "COMPLETED"
    assert with_waits(etas[1:], stops, now)[0]["eta_min"] == 25.0


def test_shift_hours_are_editable_and_limit_the_plan(client, world, one_small_bike):
    sid, _ = one_small_bike
    get = lambda: next(s for s in client.get(f"{API}/shippers", headers=world["nv1"]).json() if s["shipper_id"] == sid)  # noqa: E731
    assert get()["shift_hours"] == 8
    url = f"{API}/shippers/{sid}"
    assert client.put(url, headers=world["nv1"], json={"shift_hours": 0}).status_code == 422
    assert client.put(url, headers=world["nv1"], json={"shift_hours": 25}).status_code == 422
    assert client.put(url, headers=world["nv1"], json={"shift_hours": 1}).status_code == 200
    assert get()["shift_hours"] == 1
    near, far = order(client, world, 0.01), order(client, world, 0.12)
    p = propose(client, world, [near, far])
    assert [s["order_id"] for r in p["routes"] for s in r["stops"]] == [near]
    assert "giờ làm" in p["unassigned"][0]["reason"]


def test_time_already_driven_today_is_subtracted(client, world, one_small_bike):
    sid, me = one_small_bike
    route = approve(client, world, propose(client, world, [order(client, world)]))["created_routes"][0]
    client.post(f"{API}/routes/{route['route_id']}/start", headers=me)
    client.post(f"{API}/routes/{route['route_id']}/cancel", headers=world["nv1"], json={"reason": "x"})
    get_db().execute("UPDATE routes SET started_at = ?, completed_at = ? WHERE route_id = ?", (at(-479), at(0), route["route_id"]))
    today = datetime.now(timezone(timedelta(hours=7)))
    if today.hour < 8:
        pytest.skip("ca giả lập vắt qua nửa đêm")
    p = propose(client, world, [order(client, world, 0.05)])
    assert p["routes"] == [] and "giờ làm" in p["unassigned"][0]["reason"]


def test_locked_shipper_is_never_given_work(client, world):
    me, other = client.get(f"{API}/shippers", headers=world["nv1"]).json()
    client.post(f"{API}/shippers/{me['shipper_id']}/lock", headers=world["nv1"])
    oid = order(client, world)
    assert propose(client, world, [oid])["routes"][0]["shipper_id"] == other["shipper_id"]
    r = client.post(f"{API}/routes", headers=world["nv1"], json={"shipper_id": me["shipper_id"], "order_ids": [oid], "depot": DEPOT})
    assert r.status_code == 409 and "khoá" in r.json()["detail"]


def test_second_trip_takes_what_the_first_could_not_carry(client, world, one_small_bike):
    sid, me = one_small_bike
    ids = [order(client, world, d, kg=8) for d in (0.01, 0.012, 0.014)]
    p = propose(client, world, ids)
    assert p["unassigned"] == [] and [r["trip_no"] for r in p["routes"]] == [1, 2, 3]
    starts = [r["start_at"] for r in p["routes"]]
    assert starts == sorted(starts) and len(set(starts)) == 3
    done = approve(client, world, p)
    assert done["failed_groups"] == [] and [r["trip_no"] for r in done["created_routes"]] == [1, 2, 3]

    one, two, _ = [r["route_id"] for r in done["created_routes"]]
    assert client.post(f"{API}/routes/{one}/start", headers=me).status_code == 200
    both = client.post(f"{API}/routes/{two}/start", headers=me)
    assert both.status_code == 409 and f"#{one}" in both.json()["detail"]
    status = lambda: get_db().one("SELECT status FROM shippers WHERE shipper_id = ?", (sid,))["status"]  # noqa: E731
    first_order = done["created_routes"][0]["stops"][0]["order_id"]
    assert client.post(f"{API}/routes/{one}/orders/{first_order}/deliver", headers=me,
                       json={"no_code_reason": "khách quên"}).status_code == 200
    assert status() == "BUSY"
    assert client.post(f"{API}/routes/{two}/start", headers=me).status_code == 200
    for rid in (two, done["created_routes"][2]["route_id"]):
        client.post(f"{API}/routes/{rid}/cancel", headers=world["nv1"], json={"reason": "x"})
    assert status() == "AVAILABLE"


def test_orders_ready_now_go_before_one_that_opens_later(client, world, one_small_bike):
    later = order(client, world, 0.01, kg=8, ready_at=at(70), deadline=at(200))
    now = [order(client, world, d, kg=8) for d in (0.012, 0.014)]
    p = propose(client, world, [later, *now])
    assert [r["stops"][0]["order_id"] for r in p["routes"]][-1] == later
    assert p["summary"]["late_orders"] == 0 and p["routes"][-1]["stops"][0]["wait_min"] < 60


def test_no_second_trip_when_one_is_enough(client, world, one_small_bike):
    p = propose(client, world, [order(client, world, d, kg=2) for d in (0.01, 0.012, 0.014)])
    assert [r["trip_no"] for r in p["routes"]] == [1]


def test_breakdown_releases_the_waiting_trips(client, world, one_small_bike):
    sid, me = one_small_bike
    done = approve(client, world, propose(client, world, [order(client, world, d, kg=8) for d in (0.01, 0.012)]))
    one, two = done["created_routes"]
    client.post(f"{API}/routes/{one['route_id']}/start", headers=me)
    assert client.post(f"{API}/routes/{one['route_id']}/exceptions", headers=me,
                       json={"category": "VEHICLE_BREAKDOWN"}).status_code == 201
    later = client.get(f"{API}/routes/{two['route_id']}", headers=world["nv1"]).json()
    assert later["status"] == "CANCELLED"
    assert client.get(f"{API}/orders/{two['stops'][0]['order_id']}", headers=world["nv1"]).json()["status"] == "CONFIRMED"


def test_load_utilization_in_kpi(client, world, one_small_bike):
    _, me = one_small_bike
    empty = client.get(f"{API}/reports/kpi", headers=world["nv1"]).json()["load"]
    assert empty == {"routes": 0, "rate": None, "vehicles": []}
    route = approve(client, world, propose(client, world, [order(client, world, 0.01, kg=4), order(client, world, 0.011, kg=3)]))["created_routes"][0]
    client.post(f"{API}/routes/{route['route_id']}/start", headers=me)
    load = client.get(f"{API}/reports/kpi", headers=world["nv1"]).json()["load"]
    assert load["routes"] == 1 and load["rate"] == 0.7
    assert load["vehicles"] == [{"plate_number": "59-NHO", "vehicle_type": "MOTORBIKE", "routes": 1, "load_kg": 7.0,
                                 "capacity_kg": 10.0, "rate": 0.7}]


def test_old_database_gets_the_new_columns_and_keeps_its_rows(tmp_path):
    path = tmp_path / "cu.db"
    ExtDB(str(path)).close()
    con = sqlite3.connect(path)
    for table, col in (("orders", "ready_at"), ("shippers", "shift_hours"), ("routes", "trip_no")):
        con.execute(f"ALTER TABLE {table} DROP COLUMN {col}")
    con.execute("PRAGMA foreign_keys = OFF")
    con.execute("INSERT INTO shippers(user_id, vehicle_id) VALUES (999, 'X')")
    con.commit()
    con.close()
    db = ExtDB(str(path))
    assert db.one("SELECT vehicle_id, shift_hours FROM shippers WHERE user_id = 999") == {"vehicle_id": "X", "shift_hours": 8}
    db.one("SELECT ready_at FROM orders")
    db.one("SELECT trip_no FROM routes")
    db.close()


@pytest.mark.parametrize("window,suggested", [(None, 1), (300, 0)])
def test_reorder_is_not_suggested_when_it_only_makes_the_driver_wait(client, world, monkeypatch, window, suggested):
    from logistics.features.delivery_routes import reopt_service
    pos = {}

    def line_matrix(client_, origin, geo_stops):
        p = [0.0] + [pos[g.order_id] for g in geo_stops]
        t = [[abs(a - b) * 60.0 for b in p] for a in p]
        return t, t

    monkeypatch.setattr(reopt_service, "matrices_from_osrm", line_matrix)
    ks = [1, 5, 3, 7, 2, 6, 4]
    ids = [order(client, world, 0.004 * k, deadline=at(400 if k == 2 else 60)) for k in ks]
    for oid, k in zip(ids, ks):
        pos[f"ORD{oid:06d}"] = float(k)
    if window:
        get_db().execute("UPDATE orders SET ready_at = ? WHERE order_id = ?", (at(window), ids[4]))
    sid = client.get(f"{API}/shippers", headers=world["nv1"]).json()[0]["shipper_id"]
    rid = client.post(f"{API}/routes", headers=world["nv1"], json={"shipper_id": sid, "order_ids": ids, "depot": DEPOT,
                                                                 "optimize": False}).json()["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={"lat": 10.9, "lng": 106.9})
    assert len(client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json()) == suggested


def test_customer_behind_a_waiting_stop_sees_the_later_eta(client, world):
    first, second = order(client, world, 0.02), order(client, world, 0.03)
    sid = client.get(f"{API}/shippers", headers=world["nv1"]).json()[0]["shipper_id"]
    rid = client.post(f"{API}/routes", headers=world["nv1"], json={"shipper_id": sid, "order_ids": [first, second],
                                                                 "depot": DEPOT, "optimize": False}).json()["route_id"]
    client.post(f"{API}/routes/{rid}/start", headers=world["ship1"])
    client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"], json={**DEPOT, "timestamp": at(-1)})
    eta = lambda: client.get(f"{API}/orders/{second}", headers=world["kh1"]).json()["eta"]["eta_min"]  # noqa: E731
    live = lambda: client.get(f"{API}/monitor", headers=world["nv1"]).json()[0]["live"]  # noqa: E731
    before, last = eta(), live()["eta_to_last_stop_min"]
    get_db().execute("UPDATE orders SET ready_at = ? WHERE order_id = ?", (at(90), first))
    assert eta() > before + 60
    now = live()
    assert now["stop_etas"][1]["eta_min"] == eta() and now["stop_etas"][0]["wait_min"] > 60
    assert now["eta_to_last_stop_min"] > last + 60


def test_manual_route_over_the_shift_is_allowed_but_warned(client, world, one_small_bike):
    sid, _ = one_small_bike
    client.put(f"{API}/shippers/{sid}", headers=world["nv1"], json={"shift_hours": 1})
    make = lambda oid: client.post(f"{API}/routes", headers=world["nv1"], json={  # noqa: E731
        "shipper_id": sid, "order_ids": [oid], "depot": DEPOT, "optimize": False}).json()
    near = make(order(client, world, 0.01))
    assert not any("giờ làm" in w for w in near["warnings"])
    client.post(f"{API}/routes/{near['route_id']}/cancel", headers=world["nv1"], json={"reason": "x"})
    far = make(order(client, world, 0.3))
    assert any("giờ làm" in w for w in far["warnings"])
