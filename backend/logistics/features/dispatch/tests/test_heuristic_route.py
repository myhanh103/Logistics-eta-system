import math

from delivery_flow import API, DEPOT, confirmed, iso, make_route


def _matrix(points):
    return [[abs(a - b) * 100.0 for b in points] for a in points]


def _length(order, t, start=0):
    cur, total = start, 0.0
    for i in order:
        total += t[cur][i]
        cur = i
    return total


def test_heuristic_finds_optimum_on_a_line():
    from logistics.features.dispatch.heuristic import nn_two_opt
    pts = [0, 5, 1, 7, 3, 2, 6, 4, 8]
    t = _matrix(pts)
    order = nn_two_opt(t, list(range(1, 9)))
    assert sorted(order) == list(range(1, 9))
    assert math.isclose(_length(order, t), 8 * 100.0)


def test_heuristic_never_worse_than_input_and_respects_locked_first():
    import random
    from logistics.features.dispatch.heuristic import nn_two_opt
    rnd = random.Random(7)
    for _ in range(30):
        n = rnd.randint(6, 12)
        xy = [(rnd.random(), rnd.random()) for _ in range(n + 1)]
        t = [[math.dist(a, b) for b in xy] for a in xy]
        initial = list(range(1, n + 1))
        rnd.shuffle(initial)
        out = nn_two_opt(t, initial, locked_first=initial[0])
        assert out[0] == initial[0] and sorted(out) == sorted(initial)
        assert _length(out, t) <= _length(initial, t) + 1e-9


def test_heuristic_circle_is_perfect_tour():
    from logistics.features.dispatch.heuristic import nn_two_opt
    n = 10
    xy = [(0.0, 0.0)] + [(math.cos(2 * math.pi * k / n), math.sin(2 * math.pi * k / n)) for k in range(n)]
    xy[0] = xy[1]
    t = [[math.dist(a, b) for b in xy] for a in xy]
    initial = [1, 6, 3, 8, 2, 9, 4, 7, 5, 10]
    out = nn_two_opt(t, initial, locked_first=1)
    assert _length(out, t) <= _length(initial, t)
    chord = 2 * math.sin(math.pi / n)
    assert _length(out, t) <= (n - 1) * chord + 1e-9


def test_create_route_over_five_stops_is_optimized_and_says_heuristic(client, world):
    offsets = [4, 1, 6, 2, 7, 3, 5]
    orders = [confirmed(client, world, lat=DEPOT["lat"] + 0.004 * k, lng=DEPOT["lng"], name=f"H{k}") for k in offsets]
    route = make_route(client, world, orders, optimize=True)
    assert route["optimized"] == 1
    assert any("heuristic" in w for w in route["warnings"])
    by_id = {o["order_id"]: k for o, k in zip(orders, offsets)}
    seq = [by_id[s["order_id"]] for s in sorted(route["stops"], key=lambda s: s["seq"])]
    assert seq == [1, 2, 3, 4, 5, 6, 7]


def test_create_route_without_optimize_keeps_order_no_heuristic_note(client, world):
    orders = [confirmed(client, world, lat=DEPOT["lat"] + 0.004 * k, lng=DEPOT["lng"], name=f"H{k}")
              for k in (3, 1, 2, 4, 5, 6)]
    route = make_route(client, world, orders, optimize=False)
    assert route["optimized"] == 0 and not any("heuristic" in w for w in route["warnings"])


def test_reopt_suggestion_over_five_stops_uses_heuristic_and_locks_first(client, world, monkeypatch):
    from logistics.features.delivery_routes import reopt_service
    pos = {}

    def line_matrix(client_, origin, geo_stops):
        p = [0.0] + [pos[g.order_id] for g in geo_stops]
        t = _matrix(p)
        return t, t

    monkeypatch.setattr(reopt_service, "matrices_from_osrm", line_matrix)
    ks = [1, 5, 3, 7, 2, 6, 4]
    orders = [confirmed(client, world, lat=DEPOT["lat"] + 0.004 * k, lng=DEPOT["lng"], name=f"H{k}") for k in ks]
    for o, k in zip(orders, ks):
        pos[o["order_code"]] = float(k)
    route = make_route(client, world, orders, optimize=False)
    rid = route["route_id"]
    assert client.post(f"{API}/routes/{rid}/start", headers=world["ship1"]).status_code == 200
    assert client.post(f"{API}/routes/{rid}/gps", headers=world["ship1"],
                       json={"lat": 10.9, "lng": 106.9}).status_code == 200
    sugg = client.get(f"{API}/routes/{rid}/reopt-suggestions", headers=world["nv1"]).json()
    assert len(sugg) == 1
    s = sugg[0]
    k_of = {o["order_code"]: k for o, k in zip(orders, ks)}
    assert [k_of[c] for c in s["current_sequence"]] == ks
    assert [k_of[c] for c in s["proposed_sequence"]] == [1, 2, 3, 4, 5, 6, 7]
    assert "heuristic" in s["reason"]


def test_locked_first_stays_first_even_if_not_first_in_input():
    from logistics.features.dispatch.heuristic import nn_two_opt
    t = _matrix([0, 1, 2, 3, 4])
    assert nn_two_opt(t, [2, 1, 3, 4], locked_first=4)[0] == 4
    assert nn_two_opt(t, [1], locked_first=1) == [1]


def test_create_route_over_five_stops_serves_the_urgent_order_first(client, world):
    relaxed = [confirmed(client, world, lat=DEPOT["lat"] + 0.004 * k, lng=DEPOT["lng"], name=f"H{k}") for k in range(1, 6)]
    urgent = confirmed(client, world, lat=DEPOT["lat"] - 0.02, lng=DEPOT["lng"], name="Gấp", deadline=iso(12 * 60))
    route = make_route(client, world, [*relaxed, urgent], optimize=True)
    first = min(route["stops"], key=lambda s: s["seq"])
    assert first["order_id"] == urgent["order_id"]
    assert any("hạn giao" in w and "heuristic" in w for w in route["warnings"])


def test_replan_over_five_stops_moves_the_urgent_stop_forward_and_keeps_the_next_one():
    from logistics.features.delivery_routes.reopt_service import _heuristic_replan
    from logistics.features.tracking.eta_gateway import Stop
    t = _matrix([0, 1, 2, 3, 4, 5, -3])
    codes = ["A", "B", "C", "D", "E", "F"]
    stops = [Stop(c, i + 1, 0.0, 700.0 if c == "F" else None) for i, c in enumerate(codes)]
    res = _heuristic_replan(t, t, stops, codes)
    assert res.adopted
    assert res.chosen.sequence[:2] == ["A", "F"]
    assert "hạn giao" in res.reason
