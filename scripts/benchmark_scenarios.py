from __future__ import annotations

import argparse
import math
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from logistics.core import config  # noqa: F401
from logistics.features.dispatch import dispatch_planner as dp  # noqa: F401
from logistics.features.dispatch import vrp_service as vrp  # noqa: F401

KHO_1, KHO_2 = (10.7769, 106.7009), (10.8500, 106.7700)
VND_KM, VND_GIO = 5_000, 40_000
MAX_STOPS, SPEED = 20, 25 / 3.6


def dist(a, b):
    return math.hypot((a[0] - b[0]) * 111_200, (a[1] - b[1]) * 109_200) * 1.3


def scatter(r, n, spread=0.04, center=KHO_1):
    return [(center[0] + r.gauss(0, spread), center[1] + r.gauss(0, spread)) for _ in range(n)]


def times(pts):
    return [[dist(a, b) / SPEED for b in pts] for a in pts]


def make_jobs(r, n, due=None, window=0.0):
    out = []
    for _ in range(n):
        ready = r.choice((1, 2, 3)) * 3600.0 if r.random() < window else 0.0
        limit = ready + 7200 if ready else r.uniform(*due) * 60 if due else None
        out.append(dp.Job(r.uniform(1, 15), limit, r.uniform(120, 300), ready))
    return out


def fleet(n, cap, t):
    return [dp.Truck(cap, times=t, max_s=8 * 3600.0) for _ in range(n)]


def measure(jobs, trips, trucks):
    m = [(v, r, dp.route_metrics(trucks[v].times, jobs, r, s)) for v, r, s in trips if r]
    served = sum(len(r) for _, r, _ in m)
    due = sum(j.due_s is not None for j in jobs)
    late = sum(x["late_count"] for _, _, x in m) + sum(
        j.due_s is not None for i, j in enumerate(jobs, 1) if not any(i in r for _, r, _ in m))
    km = sum(x["travel_s"] for _, _, x in m) * SPEED / 1000
    hours = sum(x["duration_s"] for _, _, x in m) / 3600
    cap = sum(trucks[v].capacity_kg for v, _, _ in m)
    return {"giao": served, "đơn": len(jobs), "km": km, "phút chạy": sum(x["travel_s"] for _, _, x in m) / 60,
            "chi phí": (km * VND_KM + hours * VND_GIO) / 1000, "đúng hạn": (due - late) / due if due else None,
            "dùng tải": sum(jobs[x - 1].weight_kg for _, r, _ in m for x in r) / cap if cap else None,
            "khả thi": float(all(dp.fits(jobs, trucks[v], r) and dp.in_shift(None, jobs, trucks[v], r) for v, r, s in trips if r and not s))}


def ours(jobs, trucks, limit_s=0.6):
    routes, _ = dp.solve(trucks[0].times, jobs, trucks, max_stops=MAX_STOPS, time_limit_s=limit_s)
    return vrp._later_trips(jobs, routes, trucks, MAX_STOPS)


def sweep(jobs, trucks, pts):
    orders = [{"lat": a, "lng": b} for a, b in pts[1:]]
    routes = vrp._sweep(orders, {"lat": pts[0][0], "lng": pts[0][1]}, trucks[0].times, jobs, trucks, MAX_STOPS)
    return [(v, r, 0.0) for v, r in enumerate(routes)]


def timed(f, *a):
    t0 = time.perf_counter()
    out = f(*a)
    return out, time.perf_counter() - t0


def simple(n, k, cap, **kw):
    def run(seed):
        r = random.Random(seed)
        pts = [KHO_1, *scatter(r, n)]
        trucks, jobs = fleet(k, cap, times(pts)), make_jobs(r, n, **kw)
        new, sec = timed(ours, jobs, trucks)
        old, sec0 = timed(sweep, jobs, trucks, pts)
        return {**measure(jobs, old, trucks), "giây": sec0}, {**measure(jobs, new, trucks), "giây": sec}
    return run


def two_depots(seed):
    r = random.Random(seed)
    spots = [*scatter(r, 25), *scatter(r, 25, center=KHO_2)]
    jobs = make_jobs(r, 50, due=(60, 240))
    pts = [KHO_1, *spots]
    one = fleet(6, 150, times(pts))
    old, sec0 = timed(ours, jobs, one)
    parts, total = [], 0.0
    for depot, other in ((KHO_1, KHO_2), (KHO_2, KHO_1)):
        mine = [i for i, p in enumerate(spots) if dist(depot, p) <= dist(other, p)]
        own, trucks = [jobs[i] for i in mine], fleet(3, 150, times([depot, *(spots[i] for i in mine)]))
        trips, sec = timed(ours, own, trucks)
        total += sec
        parts.append((measure(own, trips, trucks), sum(j.due_s is not None for j in own), sum(j.weight_kg for j in own)))
    a, b = parts[0][0], parts[1][0]
    both = {k: a[k] + b[k] for k in ("giao", "đơn", "km", "phút chạy", "chi phí")}
    both |= {"đúng hạn": (a["đúng hạn"] * parts[0][1] + b["đúng hạn"] * parts[1][1]) / (parts[0][1] + parts[1][1]),
             "dùng tải": (parts[0][2] + parts[1][2]) / (parts[0][2] / a["dùng tải"] + parts[1][2] / b["dùng tải"]),
             "khả thi": min(a["khả thi"], b["khả thi"]), "giây": total}
    return {**measure(jobs, old, one), "giây": sec0}, both


def strict_deadline(seed):
    r = random.Random(seed)
    pts = [KHO_1, *scatter(r, 12, 0.02)]
    t = times(pts)
    jobs = make_jobs(r, 12)
    jobs[r.randrange(12)] = dp.Job(5, 25 * 60.0, 120)
    trucks = fleet(1, 300, t)
    blind = [dp.Job(j.weight_kg, None, j.service_s) for j in jobs]
    (old, _), sec0 = timed(lambda: dp.solve(t, blind, trucks, max_stops=MAX_STOPS, time_limit_s=0.6))
    new, sec = timed(ours, jobs, trucks)
    return {**measure(jobs, [(0, old[0], 0.0)], trucks), "giây": sec0}, {**measure(jobs, new, trucks), "giây": sec}


def breakdown(seed):
    r = random.Random(seed)
    pts = [KHO_1, *scatter(r, 9)]
    t, jobs = times(pts), make_jobs(r, 9, due=(60, 150))
    truck = fleet(1, 300, t)[0]
    route = dp.solve(t, jobs, [truck], max_stops=MAX_STOPS, time_limit_s=0.3)[0][0]
    spot, left = route[2], route[3:]
    so_far = dp.route_metrics(t, jobs, route[:3])
    now = so_far["duration_s"]
    rest = [dp.Job(jobs[x - 1].weight_kg, jobs[x - 1].due_s - now, jobs[x - 1].service_s) for x in left]
    done = {"km": so_far["travel_s"] * SPEED / 1000, "late": so_far["late_count"]}

    def report(own_t, own_jobs, own_route, sec):
        m = dp.route_metrics(own_t, own_jobs, own_route)
        km = done["km"] + m["travel_s"] * SPEED / 1000
        late = done["late"] + m["late_count"]
        return {"giao": 9, "đơn": 9, "km": km, "phút chạy": (so_far["travel_s"] + m["travel_s"]) / 60,
                "chi phí": (km * VND_KM + (now + m["duration_s"]) / 3600 * VND_GIO) / 1000, "đúng hạn": (9 - late) / 9,
                "dùng tải": None, "khả thi": 1.0, "giây": sec}
    idx = [spot, *left]
    wait_t = [[t[a][b] + (3600 if i == 0 and j else 0) for j, b in enumerate(idx)] for i, a in enumerate(idx)]
    old = report(wait_t, rest, list(range(1, len(left) + 1)), 0.0)
    old["phút chạy"] -= 60
    old["km"] -= 3600 * SPEED / 1000
    old["chi phí"] -= 3600 * SPEED / 1000 * VND_KM / 1000
    idx2 = [0, *left, spot]
    help_t = [[t[a][b] for b in idx2] for a in idx2]
    own = [*rest, dp.Job(service_s=config.PICKUP_S)]
    new, sec = timed(dp.insert_after_pickup, help_t, own, [], len(idx2) - 1, list(range(1, len(left) + 1)))
    return old, report(help_t, own, new, sec)


def new_orders(seed):
    r = random.Random(seed)
    pts = [KHO_1, *scatter(r, 28)]
    t, jobs = times(pts), make_jobs(r, 28, due=(60, 240))
    trucks = fleet(3, 300, t)
    base = [list(x) for x in dp.solve(t, jobs[:24], trucks, max_stops=MAX_STOPS, time_limit_s=0.5)[0]]
    cost = lambda rs: dp.plan_cost(t, jobs, rs, trucks)  # noqa: E731
    old, new = [list(x) for x in base], [list(x) for x in base]
    t0 = time.perf_counter()
    for x in range(25, 29):
        v = min(range(3), key=lambda i: t[old[i][-1]][x] if old[i] else t[0][x])
        old[v].append(x)
        new = min(([*new[:i], [*new[i][:p], x, *new[i][p:]], *new[i + 1:]] for i in range(3) for p in range(1, len(new[i]) + 1)), key=cost)
    sec = time.perf_counter() - t0
    pack = lambda rs: [(v, q, 0.0) for v, q in enumerate(rs)]  # noqa: E731
    return {**measure(jobs, pack(old), trucks), "giây": 0.0}, {**measure(jobs, pack(new), trucks), "giây": sec}


def disrupted(seed):
    r = random.Random(seed)
    pts = [KHO_1, *scatter(r, 40)]
    jobs, t = make_jobs(r, 40, due=(60, 240)), times(pts)
    old = dp.solve(t, jobs, fleet(5, 150, t), max_stops=MAX_STOPS, time_limit_s=0.6)[0]
    core = pts[r.randrange(1, 41)]
    jam = [dist(core, p) / 1.3 < 1500 for p in pts]
    slow = [[x * (4 if jam[i] or jam[j] else 1) for j, x in enumerate(row)] for i, row in enumerate(t)]
    trucks = fleet(5, 150, slow)
    new, sec = timed(ours, jobs, trucks)
    out = []
    for trips, s in (([(v, q, 0.0) for v, q in enumerate(old)], 0.0), (new, sec)):
        m = {**measure(jobs, trips, trucks), "giây": s}
        real = sum(t[a][b] for _, q, _ in trips for a, b in zip([0, *q], q)) * SPEED / 1000
        m["chi phí"] += (real - m["km"]) * VND_KM / 1000
        out.append({**m, "km": real})
    return out[0], out[1]


SCENARIOS = [
    ("A", "1 kho, 10 đơn, 1 xe", "chia theo góc", "bộ chia đơn", simple(10, 1, 150, due=(60, 180))),
    ("B", "1 kho, 100 đơn, 10 xe", "chia theo góc", "bộ chia đơn", simple(100, 10, 150, due=(60, 240))),
    ("B2", "như B, xe nhỏ 60 kg, 30% đơn hẹn khung 2 giờ", "chia theo góc", "bộ chia đơn, nhiều lượt", simple(100, 10, 60, due=(60, 240), window=0.3)),
    ("C", "2 kho, 50 đơn, 6 xe", "dồn về một kho", "kho gần nhất", two_depots),
    ("D", "1 đơn gấp 25 phút trong 12 đơn", "đường ngắn nhất", "có xét hạn", strict_deadline),
    ("E", "xe hỏng sau điểm thứ 3", "chờ sửa 60 phút", "xe rảnh tới lấy hàng", breakdown),
    ("F", "4 đơn mới khi 3 xe đang chạy", "nối vào cuối", "chèn chỗ tốt nhất", new_orders),
    ("G", "một vùng tắc, chậm gấp 4", "giữ nguyên", "xếp lại", disrupted)]
COLS = [("giao", "Đơn giao được", "{:.1f}"), ("km", "Km", "{:.1f}"), ("phút chạy", "Phút chạy", "{:.0f}"), ("chi phí", "Chi phí (nghìn đ)", "{:.0f}"),
        ("đúng hạn", "Đúng hạn", "{:.0%}"), ("dùng tải", "Dùng tải", "{:.0%}"), ("khả thi", "Khả thi", "{:.0%}"), ("giây", "Giây tính", "{:.2f}")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--out", type=Path, default=ROOT / "docs/ket-qua/kich_ban_mo_phong.md")
    a = ap.parse_args()
    config.DISPATCH_PLAN_S = 0.6
    lines = ["# Bảng đo 7 kịch bản vận hành", "",
             f"Tạo bằng `python scripts/benchmark_scenarios.py --runs {a.runs}`. Mỗi dòng là trung bình {a.runs} ca.", "",
             "**Dữ liệu tổng hợp**: điểm giao rải quanh hai kho giả định ở TP.HCM, đường chim bay x 1,3, 25 km/h, giao 2–5 phút mỗi điểm, "
             f"đơn giá giả định {VND_KM:,} đ/km và {VND_GIO:,} đ/giờ. Chỉ dùng để so hai cách trong cùng điều kiện, không phải kết quả ngoài đời. "
             "Sai số ETA không có trong bảng vì chưa có chuyến đo thật.", "",
             "| Kịch bản | Cách | " + " | ".join(c[1] for c in COLS) + " |", "|---|---|" + "---:|" * len(COLS)]
    for code, what, old_name, new_name, run in SCENARIOS:
        res = [run(s) for s in range(a.runs)]
        for side, name in ((0, old_name), (1, new_name)):
            cells = []
            for key, _, fmt in COLS:
                vals = [x[side][key] for x in res if x[side][key] is not None]
                cells.append(fmt.format(statistics.mean(vals)) if vals else "–")
            lines.append(f"| {f'**{code}.** {what}' if side == 0 else ''} | {name} | " + " | ".join(cells) + " |")
        print(lines[-2], lines[-1], sep="\n", flush=True)
    lines += ["", "Đơn có hạn mà không giao được tính là không đúng hạn. \"Khả thi\": mọi tuyến lượt đầu đủ tải, đúng vùng, trong 8 giờ làm.", ""]
    a.out.write_text("\n".join(lines), encoding="utf-8")
    print("Đã ghi", a.out)


if __name__ == "__main__":
    main()
