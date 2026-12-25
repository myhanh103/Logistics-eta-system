from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from delivery_flow import _euclid_matrices, confirmed, iso, make_route, shipper_id
from instant_orders import API, DROP, LINE, PICK, ids, online, place

from logistics.features.simulation import simulation_service


def get(client, h, path, who="nv1"):
    r = client.get(f"{API}{path}", headers=h[who])
    assert r.status_code == 200, r.text
    return r.json()


def post(client, h, path, who="nv1", body=None):
    return client.post(f"{API}{path}", headers=h[who], json=body)


def order_of(client, h, order):
    return get(client, h, f"/orders/{order['order_id']}")


def break_vehicle(client, h, rid, who="ship1"):
    r = post(client, h, f"/routes/{rid}/exceptions", who, {"category": "VEHICLE_BREAKDOWN"})
    assert r.status_code == 201, r.text


def messages(client, h, who):
    return [n["message"] for n in get(client, h, "/notifications", who)]


def instant_route(client, h, who="ship1", pickup=True, **extra):
    post(client, h, "/shippers/me/accepting", "ship2", {"accepting": False})
    online(client, h, who, 0.001)
    order = order_of(client, h, place(client, h, **extra))
    rid = order["route"]["route_id"]
    assert post(client, h, f"/routes/{rid}/start", who).status_code == 200
    if pickup:
        pid = get(client, h, f"/routes/{rid}", who)["pickups"][0]["pickup_id"]
        assert post(client, h, f"/routes/{rid}/pickups/{pid}/confirm", who).status_code == 200
    return rid, order


def test_simulation_handles_routes_longer_than_the_exact_solver(client, world, monkeypatch):
    monkeypatch.setattr(simulation_service, "matrices_from_osrm", _euclid_matrices)
    orders = [confirmed(client, world, lat=10.78 + i * 0.004, lng=106.70 + i * 0.003, deadline=iso(9000)) for i in range(6)]
    rid = make_route(client, world, orders)["route_id"]
    extra = confirmed(client, world, lat=10.79, lng=106.71)
    r = post(client, world, f"/routes/{rid}/simulate", body={"scenario": "add_order", "add_order": {"lat": 10.79, "lng": 106.71}})
    assert r.status_code == 200 and len(r.json()["result"]["sequence"]) == 7, r.text
    r = post(client, world, f"/routes/{rid}/simulate/apply", body={"scenario": "add_order", "add_order_id": extra["order_id"]})
    assert r.status_code == 200 and len(r.json()["stops"]) == 7, r.text


def test_order_added_while_the_route_starts_is_not_stranded(client, world, monkeypatch):
    monkeypatch.setattr(simulation_service, "matrices_from_osrm", _euclid_matrices)
    rid = make_route(client, world, [confirmed(client, world)])["route_id"]
    extra = confirmed(client, world, lat=10.79, lng=106.71)
    real = simulation_service.simulate

    def slow(*args, **kwargs):
        result = real(*args, **kwargs)
        assert post(client, world, f"/routes/{rid}/start", "ship1").status_code == 200
        return result
    monkeypatch.setattr(simulation_service, "simulate", slow)
    r = post(client, world, f"/routes/{rid}/simulate/apply", body={"scenario": "add_order", "add_order_id": extra["order_id"]})
    assert r.status_code == 200, r.text
    assert order_of(client, world, extra)["status"] == "IN_DELIVERY"


def test_rescue_is_refused_when_the_helper_broke_down_too(client, world):
    r1 = make_route(client, world, [confirmed(client, world)])["route_id"]
    r2 = make_route(client, world, [confirmed(client, world, user="kh2", lat=10.785)], shipper=1)["route_id"]
    for rid, who in ((r1, "ship1"), (r2, "ship2")):
        assert post(client, world, f"/routes/{rid}/start", who).status_code == 200
    break_vehicle(client, world, r1)
    decision = post(client, world, f"/routes/{r1}/rescue").json()
    assert decision["status"] == "PROPOSED", decision
    break_vehicle(client, world, r2, "ship2")
    r = post(client, world, f"/dispatch-decisions/{decision['decision_id']}/approve")
    assert r.status_code == 409, r.text


def test_running_shipper_out_of_hours_gets_no_extra_order(client, world, db):
    rid, _ = instant_route(client, world)
    post(client, world, "/shippers/me/accepting", "ship2", {"accepting": False})
    db.execute("UPDATE shippers SET shift_hours = 0.0001")
    db.execute("UPDATE routes SET started_at = ? WHERE route_id = ?", (iso(-600), rid))
    assert order_of(client, world, place(client, world))["status"] == "CONFIRMED"


def test_pickup_of_a_declined_order_cannot_be_confirmed(client, world):
    post(client, world, "/shippers/me/accepting", "ship2", {"accepting": False})
    rid, _ = instant_route(client, world)
    second = place(client, world, lat=10.79)
    pid = get(client, world, f"/routes/{rid}", "ship1")["pickups"][-1]["pickup_id"]
    assert post(client, world, f"/routes/{rid}/orders/{second['order_id']}/decline", "ship1", {"reason": ""}).status_code == 200
    assert post(client, world, f"/routes/{rid}/pickups/{pid}/confirm", "ship1").status_code == 409


def test_ignored_ping_does_not_advance_the_chosen_road(client, world, db):
    choice = {"distance_km": 2, "duration_min": 8, "geometry": LINE}
    rid, _ = instant_route(client, world, route_choice=choice)
    at = datetime.now(timezone.utc) - timedelta(minutes=3)
    body = {**PICK, "timestamp": at.isoformat()}
    assert post(client, world, f"/routes/{rid}/gps", "ship1", body).json()["ignored"] is False
    jump = {"lat": DROP["lat"] - 0.0001, "lng": DROP["lng"], "timestamp": (at + timedelta(seconds=1)).isoformat()}
    assert post(client, world, f"/routes/{rid}/gps", "ship1", jump).json()["ignored"] is True
    assert db.one("SELECT via_done_at FROM route_stops WHERE route_id = ?", (rid,))["via_done_at"] is None


def test_first_ping_far_from_the_trip_is_not_trusted(client, world):
    rid = make_route(client, world, [confirmed(client, world, deadline=iso(7200))])["route_id"]
    post(client, world, f"/routes/{rid}/start", "ship1")
    r = post(client, world, f"/routes/{rid}/gps", "ship1", {"lat": 48.8566, "lng": 2.3522})
    assert r.status_code == 200 and r.json()["ignored"] is True, r.text
    assert not any("muộn" in m for m in messages(client, world, "kh1"))
    r = post(client, world, f"/routes/{rid}/gps", "ship1", {"lat": 10.7770, "lng": 106.7010})
    assert r.json()["ignored"] is False
    r = post(client, world, f"/routes/{rid}/gps", "ship1", {"lat": 10.7771, "lng": 106.7011, "timestamp": "2020-01-01T00:00:00Z"})
    assert r.status_code == 422


def test_moving_the_destination_drops_the_chosen_road(client, world):
    for who in ("ship1", "ship2"):
        post(client, world, "/shippers/me/accepting", who, {"accepting": False})
    order = place(client, world, route_choice={"distance_km": 2, "duration_min": 8, "geometry": LINE})
    r = client.put(f"{API}/orders/{order['order_id']}", headers=world["nv1"], json={"lat": 10.7550, "lng": 106.6650})
    assert r.status_code == 200 and r.json()["route_choice"] is None, r.text


def test_route_cannot_start_or_grow_with_a_broken_vehicle(client, world, db):
    rid = make_route(client, world, [confirmed(client, world)])["route_id"]
    extra = confirmed(client, world, lat=10.79)
    db.execute("UPDATE vehicles SET status = 'MAINTENANCE'")
    assert post(client, world, f"/routes/{rid}/start", "ship1").status_code == 409
    assert post(client, world, f"/routes/{rid}/orders", body={"order_id": extra["order_id"]}).status_code == 409


def test_breakdown_before_leaving_returns_the_orders(client, world):
    order = confirmed(client, world)
    rid = make_route(client, world, [order])["route_id"]
    break_vehicle(client, world, rid)
    assert get(client, world, f"/routes/{rid}")["status"] == "CANCELLED"
    assert order_of(client, world, order)["status"] == "CONFIRMED"


@pytest.mark.parametrize("start", [True, False])
def test_breakdown_before_pickup_sends_someone_else(client, world, start):
    online(client, world, "ship1", 0.001)
    online(client, world, "ship2", 0.02)
    order = order_of(client, world, place(client, world))
    rid = order["route"]["route_id"]
    if start:
        post(client, world, f"/routes/{rid}/start", "ship1")
    break_vehicle(client, world, rid)
    now = order_of(client, world, order)
    assert now["status"] == "ASSIGNED" and now["shipper"]["full_name"] == "SHIP2"
    assert not any("xe hỏng khác" in m for m in messages(client, world, "nv1"))


def test_failed_dispatch_leaves_the_order_untouched(client, world, db):
    from delivery_flow import new_order
    order = new_order(client, world)
    assert post(client, world, f"/orders/{order['order_id']}/dispatch").status_code == 409
    assert order_of(client, world, order)["status"] == "NEW"


def test_vehicle_with_an_old_incident_can_be_deleted(client, world):
    rid = make_route(client, world, [confirmed(client, world)])["route_id"]
    post(client, world, f"/routes/{rid}/start", "ship1")
    break_vehicle(client, world, rid)
    vid = next(v["vehicle_id"] for v in get(client, world, "/vehicles") if v["status"] == "MAINTENANCE")
    assert post(client, world, f"/vehicles/{vid}/unassign").status_code == 200
    assert client.delete(f"{API}/vehicles/{vid}", headers=world["nv1"]).status_code == 204


def test_vehicle_capacity_must_be_a_real_number(client, world):
    raw = '{"plate_number": "INF-1", "vehicle_type": "VAN", "capacity_kg": 1e999}'
    h = {**world["nv1"], "Content-Type": "application/json"}
    assert client.post(f"{API}/vehicles", headers=h, content=raw).status_code == 422
    vid = get(client, world, "/vehicles")[0]["vehicle_id"]
    assert client.put(f"{API}/vehicles/{vid}", headers=h, content='{"capacity_kg": 1e999}').status_code == 422
    assert client.put(f"{API}/vehicles/{vid}", headers=h, content='{"capacity_kg": 90000}').status_code == 422


def test_one_vehicle_goes_to_one_shipper(client, world, db):
    db.execute("UPDATE vehicles SET assigned_shipper_id = NULL")
    vid, people = get(client, world, "/vehicles")[0]["vehicle_id"], list(ids(client, world).values())[:2]
    for _ in range(15):
        with ThreadPoolExecutor(2) as pool:
            codes = sorted(pool.map(lambda s: post(client, world, f"/vehicles/{vid}/assign", body={"shipper_id": s}).status_code, people))
        assert codes == [200, 409]
        db.execute("UPDATE vehicles SET assigned_shipper_id = NULL")


def test_customer_is_told_when_the_vehicle_signal_is_lost(client, world, db):
    order = confirmed(client, world)
    rid = make_route(client, world, [order])["route_id"]
    post(client, world, f"/routes/{rid}/start", "ship1")
    post(client, world, f"/routes/{rid}/gps", "ship1", {"lat": 10.7770, "lng": 106.7010})
    assert order_of(client, world, order)["eta"]
    db.execute("UPDATE gps_locations SET created_at = ?", (iso(-1500),))
    now = order_of(client, world, order)
    assert now["eta"] is None and "Mất tín hiệu" in now["eta_reason"]


def test_shipper_hears_about_an_order_removed_from_the_route(client, world):
    a, b = confirmed(client, world), confirmed(client, world, lat=10.79)
    make_route(client, world, [a, b])
    assert post(client, world, f"/orders/{a['order_id']}/cancel", body={"reason": "khách đổi ý"}).status_code == 200
    assert any(a["order_code"] in m for m in messages(client, world, "ship1"))


def test_late_orders_and_their_causes_cover_the_same_days(client, world, db):
    order = confirmed(client, world, deadline=iso(600))
    rid = make_route(client, world, [order])["route_id"]
    post(client, world, f"/routes/{rid}/start", "ship1")
    post(client, world, f"/routes/{rid}/orders/{order['order_id']}/deliver", "ship1")
    vn = timezone(timedelta(hours=7))
    midnight = datetime.now(vn).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    done, due = midnight - timedelta(seconds=30), midnight - timedelta(hours=1)
    db.execute("UPDATE route_stops SET completed_at = ?", (done.isoformat(timespec="seconds"),))
    db.execute("UPDATE orders SET deadline = ?", (due.isoformat(timespec="seconds"),))
    for days, late in ((1, 0), (2, 1)):
        assert get(client, world, f"/reports/kpi?days={days}")["deliveries"]["late"] == late
        assert get(client, world, f"/reports/delay-causes?days={days}")["late_orders"] == late


def test_past_load_does_not_follow_the_current_vehicle(client, world, db):
    db.execute("UPDATE vehicles SET capacity_kg = 10")
    order = confirmed(client, world)
    rid = make_route(client, world, [order])["route_id"]
    post(client, world, f"/routes/{rid}/start", "ship1")
    post(client, world, f"/routes/{rid}/orders/{order['order_id']}/deliver", "ship1")
    before = get(client, world, "/reports/kpi?days=1")["load"]
    assert before["routes"] == 1 and before["rate"] == 0.3
    sid = shipper_id(client, world)
    vid = next(v["vehicle_id"] for v in get(client, world, "/vehicles") if v["assigned_shipper_id"] == sid)
    post(client, world, f"/vehicles/{vid}/unassign")
    client.put(f"{API}/vehicles/{vid}", headers=world["nv1"], json={"capacity_kg": 1000})
    assert get(client, world, "/reports/kpi?days=1")["load"] == before


def test_simulation_trip_is_marked_and_cannot_be_deleted(client, world):
    trips = client.get("/api/v1/trips", headers=world["nv1"]).json()
    assert [t["trip_id"] for t in trips if t["is_simulation"]] == ["TRIP_101"]
    assert client.delete(f"{API}/trips/TRIP_101", headers=world["nv1"]).status_code == 409


def test_every_route_can_be_replayed_by_the_simulator(client, world):
    rid = make_route(client, world, [confirmed(client, world), confirmed(client, world, lat=10.79)])["route_id"]
    trip = client.get(f"{API}/routes/{rid}", headers=world["nv1"]).json()["trip_id"]
    choices = get(client, world, "/simulation/routes")
    assert choices[0]["trip_id"] == trip and choices[0]["stops"] == 2 and choices[0]["shipper_name"] == "SHIP1"
    r = client.get(f"{API}/trips/{trip}/simulate-run", headers=world["nv1"])
    assert r.status_code == 200 and len(r.json()["stops"]) == 2
    assert client.get(f"{API}/simulation/routes", headers=world["ship1"]).status_code == 403
