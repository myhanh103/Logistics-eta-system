import math
import random
import time
from datetime import datetime, timedelta, timezone

import pytest

from logistics.features.dispatch import dispatch_planner as dp
from logistics.core.geo import haversine_km

API = "/ext/api"
DEPOT = {"lat": 10.7769, "lng": 106.7009}


def instance(n, seed, due_min=None, weights=(1, 2, 3, 5, 8)):
    r = random.Random(seed)
    pts = [(DEPOT["lat"], DEPOT["lng"])] + [(DEPOT["lat"] + r.uniform(-.05, .05), DEPOT["lng"] + r.uniform(-.05, .05))
                                           for _ in range(n)]
    t = [[haversine_km(*a, *b) * 1.3 / 25 * 3600 for b in pts] for a in pts]
    jobs = [dp.Job(r.choice(weights), r.uniform(*due_min) * 60 if due_min else None, 120) for _ in range(n)]
    return t, jobs


def check(jobs, trucks, routes, dropped, max_stops=20):
    seen = [x for r in routes for x in r] + dropped
    assert sorted(seen) == list(range(1, len(jobs) + 1))
    limit = dp.stop_limit(len(jobs), len(trucks), max_stops)
    for truck, r in zip(trucks, routes):
        assert dp.fits(jobs, truck, r) and len(r) <= limit


def test_scenario_a_one_vehicle_ten_orders():
    t, jobs = instance(10, 1)
    routes, dropped = dp.solve(t, jobs, [dp.Truck(100)], max_stops=20, time_limit_s=1)
    check(jobs, [dp.Truck(100)], routes, dropped)
    assert dropped == []


def test_scenario_b_hundred_orders_ten_vehicles_in_time():
    t, jobs = instance(100, 2, due_min=(30, 110))
    trucks = [dp.Truck(60)] * 10
    started = time.perf_counter()
    routes, dropped = dp.solve(t, jobs, trucks, max_stops=20, time_limit_s=2)
    assert time.perf_counter() - started < 10
    check(jobs, trucks, routes, dropped)
    assert max(map(len, routes)) <= math.ceil(100 / 10) + 2


def test_scenario_d_strict_deadline_goes_first():
    t = [[0, 900, 100], [900, 0, 1500], [100, 1500, 0]]
    loose = [dp.Job(), dp.Job()]
    tight = [dp.Job(due_s=920.0), dp.Job()]
    assert dp.solve(t, loose, [dp.Truck()], max_stops=5)[0] == [[2, 1]]
    assert dp.solve(t, tight, [dp.Truck()], max_stops=5)[0] == [[1, 2]]


def test_capacity_and_forbidden_points_are_hard():
    t, _ = instance(4, 3)
    jobs = [dp.Job(20), dp.Job(20), dp.Job(5), dp.Job(500)]
    trucks = [dp.Truck(30), dp.Truck(30, frozenset({3}))]
    routes, dropped = dp.solve(t, jobs, trucks, max_stops=5)
    check(jobs, trucks, routes, dropped)
    assert dropped == [4] and 3 in routes[0]


@pytest.mark.parametrize("seed", range(4))
def test_same_input_same_plan(seed):
    t, jobs = instance(8, seed, due_min=(20, 60))
    trucks = [dp.Truck(30)] * 2
    assert dp.solve(t, jobs, trucks, max_stops=20, time_limit_s=20) == dp.solve(t, jobs, trucks, max_stops=20, time_limit_s=20)


def order(client, h, dlat=0.0, dlng=0.0, kg=1.0, due_min=None):
    body = {"items": [{"item_name": "Hàng", "quantity": 1, "weight_kg": kg}], "delivery_address": "Quận 1",
            "lat": DEPOT["lat"] + dlat, "lng": DEPOT["lng"] + dlng}
    if due_min:
        body["deadline"] = (datetime.now(timezone.utc) + timedelta(minutes=due_min)).isoformat()
    r = client.post(f"{API}/orders", headers=h["kh1"], json=body)
    assert r.status_code == 201, r.text
    oid = r.json()["order_id"]
    assert client.post(f"{API}/orders/{oid}/confirm", headers=h["nv1"]).status_code == 200
    return oid


def propose(client, h, ids, **extra):
    return client.post(f"{API}/dispatch-decisions", headers=h["nv1"], json={"order_ids": ids, "depot": DEPOT, **extra})


def test_propose_changes_nothing_then_approve_creates_the_same_routes(client, world):
    ids = [order(client, world, dlat=d) for d in (0.01, 0.02, -0.01, -0.02)]
    p = propose(client, world, ids)
    assert p.status_code == 201, p.text
    p = p.json()
    assert client.get(f"{API}/routes", headers=world["nv1"]).json() == []
    assert client.get(f"{API}/orders/{ids[0]}", headers=world["nv1"]).json()["status"] == "CONFIRMED"
    assert p["reasons"] and p["routes"][0]["reasons"] and p["rejected_option"]["summary"]
    assert p["confidence"] == "low"

    r = client.post(f"{API}/dispatch-decisions/{p['decision_id']}/approve", headers=world["nv1"]).json()
    assert r["failed_groups"] == []
    got = [[s["order_code"] for s in x["stops"]] for x in r["created_routes"]]
    assert got == [[s["order_code"] for s in x["stops"]] for x in p["routes"]]
    assert all(x["optimized"] for x in r["created_routes"])

    again = client.post(f"{API}/dispatch-decisions/{p['decision_id']}/approve", headers=world["nv1"])
    assert again.status_code == 409
    row = client.get(f"{API}/dispatch-decisions", headers=world["nv1"]).json()[0]
    assert row["status"] == "APPROVED" and row["actual"]["stops"] == 4 and row["actual"]["open"] == 4


def test_reject_and_permissions(client, world):
    p = propose(client, world, [order(client, world, 0.01)]).json()
    url = f"{API}/dispatch-decisions/{p['decision_id']}"
    waiting = client.get(f"{API}/dispatch-decisions", headers=world["nv1"]).json()[0]["proposal"]
    assert waiting["routes"] == p["routes"] and waiting["reasons"] == p["reasons"]
    assert client.post(f"{url}/reject", headers=world["kh1"]).status_code == 403
    assert client.post(f"{url}/reject", headers=world["nv1"]).json()["status"] == "REJECTED"
    assert client.get(f"{API}/dispatch-decisions", headers=world["nv1"]).json()[0]["proposal"] is None
    assert client.post(f"{url}/approve", headers=world["nv1"]).status_code == 409
    assert client.post(f"{API}/dispatch-decisions/9999/approve", headers=world["nv1"]).status_code == 404


def test_stale_proposal_creates_nothing_and_can_be_retried(client, world):
    oid = order(client, world, 0.01)
    p = propose(client, world, [oid]).json()
    assert client.post(f"{API}/orders/{oid}/cancel", headers=world["nv1"], json={"reason": "khách đổi ý"}).status_code == 200
    r = client.post(f"{API}/dispatch-decisions/{p['decision_id']}/approve", headers=world["nv1"]).json()
    assert r["created_routes"] == [] and "Đã xác nhận" in r["failed_groups"][0]["reason"]
    assert client.get(f"{API}/dispatch-decisions", headers=world["nv1"]).json()[0]["status"] == "PROPOSED"


def test_overweight_order_is_left_out_with_a_reason(client, world):
    from conftest import give_vehicle
    for s in client.get(f"{API}/shippers", headers=world["nv1"]).json():
        give_vehicle(client, world, s["shipper_id"], f"NHO-{s['shipper_id']}", "MOTORBIKE", 30)
    light, heavy = order(client, world, 0.01, kg=10), order(client, world, 0.011, kg=80)
    p = propose(client, world, [light, heavy]).json()
    assert [s["order_id"] for r in p["routes"] for s in r["stops"]] == [light]
    assert "80 kg" in p["unassigned"][0]["reason"]


def test_shipper_with_less_work_today_is_preferred(client, world):
    first = propose(client, world, [order(client, world, 0.01)]).json()
    busy = first["routes"][0]["shipper_id"]
    route = client.post(f"{API}/dispatch-decisions/{first['decision_id']}/approve", headers=world["nv1"]).json()["created_routes"][0]
    assert client.post(f"{API}/routes/{route['route_id']}/cancel", headers=world["nv1"], json={"reason": "x"}).status_code == 200
    from logistics.core.db import get_db
    get_db().execute("UPDATE route_stops SET status = 'COMPLETED' WHERE route_id = ?", (route["route_id"],))
    second = propose(client, world, [order(client, world, 0.01)]).json()["routes"][0]
    assert second["shipper_id"] != busy
    assert second["alternatives"][0]["score"] < second["score"]
