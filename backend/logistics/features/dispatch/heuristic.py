from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

from logistics.features.tracking import eta_gateway as legacy
from logistics.core.geo import haversine_km
from logistics.features.orders.windows import seconds_until
from logistics.features.dispatch import dispatch_planner as planner

logger = logging.getLogger("logistics")

HEURISTIC_NOTE = ("Tuyến nhiều hơn 5 điểm: thứ tự được tối ưu bằng heuristic (nearest-neighbor + 2-opt), "
                  "không bảo đảm tối ưu tuyệt đối.")
WINDOW_NOTE = "Có đơn hẹn giờ nhận: thứ tự được sắp để ít phải đợi và ít trễ, không bảo đảm tối ưu tuyệt đối."
DEADLINE_NOTE = "Tuyến nhiều hơn 5 điểm: thứ tự được sắp bằng heuristic có xét hạn giao, không bảo đảm tối ưu tuyệt đối."
FALLBACK_SPEED_KMH = 25.0
_INF = float("inf")


def _leg(t, a: int, b: int) -> float:
    v = t[a][b]
    return _INF if v is None else float(v)


def path_cost(t, order: Sequence[int], start: int = 0) -> float:
    cur, total = start, 0.0
    for n in order:
        total += _leg(t, cur, n)
        cur = n
    return total


def nn_two_opt(t, nodes: Sequence[int], locked_first: Optional[int] = None, start: int = 0) -> List[int]:
    initial = list(nodes)
    fixed = [locked_first] if locked_first is not None else []
    if locked_first is not None:
        initial = fixed + [n for n in initial if n != locked_first]
    if len(initial) < 2:
        return initial
    free = [n for n in initial if n != locked_first]
    cur = fixed[-1] if fixed else start
    left, nn = list(free), []
    while left:
        nxt = min(left, key=lambda n: _leg(t, cur, n))
        nn.append(nxt)
        left.remove(nxt)
        cur = nxt
    best = None
    for seed in (nn, [n for n in initial if n != locked_first]):
        cand = fixed + _two_opt(t, fixed, list(seed), start)
        if best is None or path_cost(t, cand, start) < path_cost(t, best, start):
            best = cand
    return best if path_cost(t, best, start) <= path_cost(t, initial, start) else initial


def _two_opt(t, fixed: List[int], free: List[int], start: int) -> List[int]:
    cur_cost = path_cost(t, fixed + free, start)
    improved = True
    while improved:
        improved = False
        for i in range(len(free) - 1):
            for j in range(i + 1, len(free)):
                cand = free[:i] + free[i:j + 1][::-1] + free[j + 1:]
                c = path_cost(t, fixed + cand, start)
                if c < cur_cost - 1e-9:
                    free, cur_cost, improved = cand, c, True
    return free


def order_by_deadline(t, jobs: Sequence[planner.Job], nodes: Sequence[int]) -> List[int]:
    first, rest = nodes[0], nodes[1:]
    if not rest:
        return [first]
    sub = [[t[a][b] for b in nodes] for a in nodes]
    start_s = max(_leg(t, 0, first), jobs[first - 1].ready_s) + jobs[first - 1].service_s
    routes, _ = planner.solve(sub, [jobs[n - 1] for n in rest], [planner.Truck(start_s=start_s)], max_stops=len(rest))
    return [first, *(rest[i - 1] for i in routes[0])]


def travel_matrices(depot: Dict[str, float], orders: List[Dict[str, Any]]):
    geo = [legacy.GeoStop(o["order_code"], o["lat"], o["lng"], 0.0, None) for o in orders]
    try:
        return (*legacy.matrices_from_osrm(legacy.osrm_client(), (depot["lat"], depot["lng"]), geo), "OSRM")
    except Exception as exc:  # noqa: BLE001
        logger.warning("OSRM không dùng được cho heuristic, dùng khoảng cách đường chim bay: %s", exc)
    pts = [(depot["lat"], depot["lng"])] + [(o["lat"], o["lng"]) for o in orders]
    dist = [[haversine_km(*a, *b) * 1000.0 for b in pts] for a in pts]
    return [[m / 1000.0 / FALLBACK_SPEED_KMH * 3600.0 for m in row] for row in dist], dist, "STRAIGHT_LINE"


def _cost_matrix(depot: Dict[str, float], orders: List[Dict[str, Any]]):
    return travel_matrices(depot, orders)[0]


def optimize_order(depot: Dict[str, float], orders: List[Dict[str, Any]]) -> List[str]:
    t = _cost_matrix(depot, orders)
    out = nn_two_opt(t, list(range(1, len(orders) + 1)))
    return [orders[i - 1]["order_code"] for i in out]


def optimize_with_windows(depot: Dict[str, float], orders: List[Dict[str, Any]], now: datetime) -> List[str]:
    jobs = [planner.Job(0.0, seconds_until(o["deadline"], now) if o["deadline"] else None, o["service_s"],
                        seconds_until(o["ready_at"], now)) for o in orders]
    routes, _ = planner.solve(_cost_matrix(depot, orders), jobs, [planner.Truck()], max_stops=len(orders))
    return [orders[i - 1]["order_code"] for i in routes[0]]
