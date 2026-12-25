from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple

LATE_WEIGHT = 3.0
WAIT_WEIGHT = 0.5
DUE_DROP = 1.5
SOON_S = 1800.0
DROP_COST = 100_000.0
BALANCE_EXTRA = 2
_STALL_LIMIT = 300
_INF = math.inf


@dataclass(frozen=True)
class Job:
    weight_kg: float = 0.0
    due_s: Optional[float] = None
    service_s: float = 0.0
    ready_s: float = 0.0


@dataclass(frozen=True)
class Truck:
    capacity_kg: Optional[float] = None
    forbidden: FrozenSet[int] = frozenset()
    times: Any = None
    max_s: Optional[float] = None
    start_s: float = 0.0


def route_metrics(t, jobs: Sequence[Job], route: Sequence[int], start_s: float = 0.0) -> Dict[str, object]:
    clock, travel, late_s, wait_s = start_s, 0.0, 0.0, 0.0
    late = 0
    cur, arrive = 0, []
    for x in route:
        leg = t[cur][x]
        leg = _INF if leg is None else leg
        travel += leg
        clock += leg
        arrive.append(clock)
        if clock < jobs[x - 1].ready_s:
            wait_s += jobs[x - 1].ready_s - clock
            clock = jobs[x - 1].ready_s
        clock += jobs[x - 1].service_s
        due = jobs[x - 1].due_s
        if due is not None and clock > due:
            late_s += clock - due
            late += 1
        cur = x
    return {"travel_s": travel, "late_s": late_s, "late_count": late, "duration_s": clock - start_s, "arrive_s": arrive,
            "wait_s": wait_s, "back_s": clock + (t[cur][0] or 0.0)}


def _cost(t, jobs, route, truck: Truck = Truck()) -> float:
    m = route_metrics(t, jobs, route, truck.start_s)
    if route and truck.max_s is not None and m["back_s"] > truck.max_s:
        return _INF
    return m["travel_s"] + LATE_WEIGHT * m["late_s"] + WAIT_WEIGHT * m["wait_s"]


def _urgent(job: Job) -> bool:
    return job.due_s is not None and job.ready_s <= SOON_S


def _drop_cost(jobs, dropped) -> float:
    return DROP_COST * sum(DUE_DROP if _urgent(jobs[x - 1]) else 1.0 for x in dropped)


def in_shift(t, jobs, truck: Truck, route: Sequence[int]) -> bool:
    return _cost(truck.times or t, jobs, route, truck) < _INF


def plan_cost(t, jobs, routes: Sequence[Sequence[int]], trucks: Sequence[Truck]) -> float:
    served = {x for r in routes for x in r}
    return (sum(_cost(k.times or t, jobs, r, k) for k, r in zip(trucks, routes))
            + _drop_cost(jobs, [x for x in range(1, len(jobs) + 1) if x not in served]))


def stop_limit(n_jobs: int, n_trucks: int, max_stops: int) -> int:
    return min(max_stops, math.ceil(n_jobs / n_trucks) + BALANCE_EXTRA)


def fits(jobs, truck: Truck, route: Sequence[int]) -> bool:
    return (not truck.forbidden.intersection(route)
            and (truck.capacity_kg is None or sum(jobs[x - 1].weight_kg for x in route) <= truck.capacity_kg + 1e-9))


def insert_after_pickup(t, jobs: Sequence[Job], current: Sequence[int], pickup: int, orders: Sequence[int]) -> List[int]:
    best, best_cost = None, _INF
    by_due = sorted(orders, key=lambda x: (jobs[x - 1].due_s is None, jobs[x - 1].due_s or 0.0))
    for at in range(1 if current else 0, len(current) + 1):
        route = [*current[:at], pickup, *current[at:]]
        for x in by_due:
            route = min((route[:p] + [x] + route[p:] for p in range(at + 1, len(route) + 1)), key=lambda r: _cost(t, jobs, r))
        cost = _cost(t, jobs, route)
        if best is None or cost < best_cost:
            best, best_cost = route, cost
    return best


def solve(t, jobs: Sequence[Job], trucks: Sequence[Truck], *, max_stops: int, time_limit_s: float = 2.0,
          seed: int = 1) -> Tuple[List[List[int]], List[int]]:
    n, k = len(jobs), len(trucks)
    limit = stop_limit(n, k, max_stops)
    rnd = random.Random(seed)
    nodes = range(1, n + 1)

    def best_insert(route, truck, x, base):
        if len(route) >= limit or not fits(jobs, truck, [*route, x]):
            return _INF, 0
        return min((_cost(truck.times or t, jobs, route[:p] + [x] + route[p:], truck) - base, p) for p in range(len(route) + 1))

    def repair(routes, pool):
        costs = [_cost(k.times or t, jobs, r, k) for k, r in zip(trucks, routes)]
        table = {x: [best_insert(routes[v], trucks[v], x, costs[v]) for v in range(k)] for x in pool}
        dropped = []

        def urgency(x):
            opts = sorted(c for c, _ in table[x])
            if opts[0] == _INF:
                return -1.0, False, 0.0
            regret = 1e9 if len(opts) < 2 or opts[1] == _INF else opts[1] - opts[0]
            return regret, _urgent(jobs[x - 1]), -opts[0]

        while table:
            x = max(table, key=urgency)
            v = min(range(k), key=lambda i: table[x][i][0])
            delta, pos = table.pop(x)[v]
            if delta == _INF:
                dropped.append(x)
                continue
            routes[v] = routes[v][:pos] + [x] + routes[v][pos:]
            costs[v] += delta
            for y in table:
                table[y][v] = best_insert(routes[v], trucks[v], y, costs[v])
        return routes, dropped, sum(costs) + _drop_cost(jobs, dropped)

    routes, dropped, cost = repair([[] for _ in trucks], list(nodes))
    best, best_dropped, best_cost = routes, dropped, cost
    if n < 2:
        return best, best_dropped
    started, temp0, stall = time.perf_counter(), 0.02 * min(cost, DROP_COST), 0
    while stall < _STALL_LIMIT and (used := (time.perf_counter() - started) / time_limit_s) < 1:
        size = min(n, rnd.randint(2, max(3, min(12, n // 4))))
        if rnd.random() < 0.6:
            s = rnd.randint(1, n)
            removed = set(sorted(nodes, key=lambda x: (t[s][x] or 0) + (t[x][s] or 0))[:size])
        else:
            removed = set(rnd.sample(nodes, size))
        cand = repair([[x for x in r if x not in removed] for r in routes], sorted(removed | set(dropped)))
        stall += 1
        if cand[2] < cost or rnd.random() < math.exp(-(cand[2] - cost) / (temp0 * (1 - used) + 1e-9)):
            routes, dropped, cost = cand
        if cost < best_cost - 1e-6:
            best, best_dropped, best_cost, stall = routes, dropped, cost, 0
    return best, best_dropped
