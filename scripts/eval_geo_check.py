from __future__ import annotations

import argparse
import gzip
import math
import os
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_map_layers import tiles_in_bbox  # noqa: E402

AREAS = {
    "TP.HCM nội thành": (10.70, 10.88, 106.60, 106.80),
    "Hà Nội": (20.98, 21.06, 105.78, 105.88),
    "Đà Nẵng": (16.02, 16.10, 108.17, 108.26),
    "Nha Trang (ven biển)": (12.20, 12.28, 109.17, 109.22),
    "Hạ Long (ven biển)": (20.94, 20.98, 107.02, 107.12),
}
SEED = 2026


def _px_to_ll(z, x, y, px, py, extent=4096):
    n = 2 ** z
    lon = (x + px / extent) / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + py / extent) / n))))
    return lat, lon


def _read(con, z, x, y):
    import mapbox_vector_tile as mvt
    row = con.execute("SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                      (z, x, (2 ** z - 1) - y)).fetchone()
    if not row:
        return None
    d = row[0]
    return mvt.decode(gzip.decompress(d) if d[:2] == b"\x1f\x8b" else d, default_options={"y_coord_down": True})


def buildings(con, bbox, k, rng):
    pts = []
    for x, y in tiles_in_bbox(13, bbox):
        t = _read(con, 13, x, y)
        for f in (t or {}).get("building", {}).get("features", []):
            g = f["geometry"]
            ring = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0] if g["type"] == "MultiPolygon" else None
            if not ring:
                continue
            cx = sum(p[0] for p in ring) / len(ring)
            cy = sum(p[1] for p in ring) / len(ring)
            if 0 <= cx < 4096 and 0 <= cy < 4096:
                lat, lon = _px_to_ll(13, x, y, cx, cy)
                if bbox[0] <= lat <= bbox[1] and bbox[2] <= lon <= bbox[3]:
                    pts.append((lat, lon))
    rng.shuffle(pts)
    return pts[:k]


def river_points(con, bbox, k, rng):
    pts = []
    for x, y in tiles_in_bbox(13, bbox):
        t = _read(con, 13, x, y)
        for f in (t or {}).get("waterway", {}).get("features", []):
            if f["properties"].get("class") != "river":
                continue
            g = f["geometry"]
            lines = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"] if g["type"] == "MultiLineString" else []
            for line in lines:
                for (ax, ay), (bx, by) in zip(line, line[1:]):
                    t_ = rng.random()
                    cx, cy = ax + t_ * (bx - ax), ay + t_ * (by - ay)
                    if 0 <= cx < 4096 and 0 <= cy < 4096:
                        pts.append(_px_to_ll(13, x, y, cx, cy))
    rng.shuffle(pts)
    return pts[:k]


def schema_ok(lat, lon):
    return -90 <= lat <= 90 and -180 <= lon <= 180


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def main():
    ap = argparse.ArgumentParser(description="Đo bộ kiểm tra toạ độ điểm giao so với kiểm tra hiện tại.")
    ap.add_argument("--mbtiles", required=True, type=Path)
    ap.add_argument("--geo-data", type=Path, help="vn_geo_quality.sqlite (mặc định: file trong repo)")
    ap.add_argument("--n", type=int, default=1500, help="số công trình TP.HCM lấy mẫu")
    args = ap.parse_args()
    if args.geo_data:
        os.environ["EXT_GEO_DATA_PATH"] = str(args.geo_data)
    os.environ["EXT_GEO_CHECK"] = "1"
    import pandas as pd
    from logistics.features.places import geo_quality as G

    rng = random.Random(SEED)
    con = sqlite3.connect(f"file:{args.mbtiles}?mode=ro", uri=True)
    hcmc = buildings(con, AREAS["TP.HCM nội thành"], args.n, rng)
    clean = {"Công trình TP.HCM": hcmc}
    for name, bbox in list(AREAS.items())[1:]:
        clean[f"Công trình {name}"] = buildings(con, bbox, 300, rng)
    orders = pd.read_csv(ROOT / "gps_data" / "processed" / "delivery_orders.csv", encoding="utf-8-sig")
    clean["80 điểm giao mô phỏng"] = list(zip(orders.dest_lat, orders.dest_lon))
    th = pd.read_csv(ROOT / "data" / "trips_history.csv", encoding="utf-8-sig")
    ends = set(zip(th.origin_lat, th.origin_lon)) | set(zip(th.dest_lat, th.dest_lon))
    clean["Đầu/cuối tuyến R1-R3"] = sorted(ends)

    base = hcmc[:1000]
    hanoi = clean["Công trình Hà Nội"]

    def offset(p):
        d, a = rng.uniform(1000, 3000), rng.uniform(0, 2 * math.pi)
        return (p[0] + d * math.cos(a) / 111320, p[1] + d * math.sin(a) / (111320 * math.cos(math.radians(p[0]))))

    corrupt = {
        "null_island": [(0.0, 0.0)] * len(base),
        "sign_flip": [(-a, b) for a, b in base],
        "lat_div10": [(a / 10, b) for a, b in base],
        "lng_div10": [(a, b / 10) for a, b in base],
        "swapped": [(b, a) for a, b in base],
        "wrong_city": [hanoi[i % len(hanoi)] for i in range(len(base))],
        "river": river_points(con, AREAS["TP.HCM nội thành"], len(base), rng),
        "offset_1_3km": [offset(p) for p in base],
    }

    def run(points, service=""):
        os.environ["EXT_SERVICE_PROVINCES"] = service
        base_rej = sum(1 for a, b in points if not schema_ok(a, b))
        new_rej = sum(1 for a, b in points if not schema_ok(a, b) or not G.check_delivery_point(a, b).ok)
        return base_rej, new_rej, len(points)

    print("## Báo nhầm trên toạ độ thật (càng thấp càng tốt)\n")
    print("| Tập sạch | n | Hiện tại | Kiểm tra bản đồ (KTC95%) |\n|---|---|---|---|")
    for name, pts in clean.items():
        b, nr, n = run(pts)
        lo, hi = wilson(nr, n)
        print(f"| {name} | {n} | {b / n:.3f} | {nr / n:.3f} [{lo:.3f}, {hi:.3f}] |")
    print("\n## Phát hiện toạ độ lỗi (càng cao càng tốt)\n")
    print("| Loại lỗi | n | Hiện tại | Kiểm tra bản đồ | + giới hạn khu vực TP.HCM |\n|---|---|---|---|---|")
    for name, pts in corrupt.items():
        b, nr, n = run(pts)
        _, ns, _ = run(pts, service="Hồ Chí Minh")
        print(f"| {name} | {n} | {b / n:.3f} | {nr / n:.3f} | {ns / n:.3f} |")
    b, nr, n = run(hcmc, service="Hồ Chí Minh")
    print(f"\nBáo nhầm trên công trình TP.HCM khi bật giới hạn khu vực TP.HCM: {nr / n:.3f} (n={n})")
    os.environ["EXT_SERVICE_PROVINCES"] = ""
    reasons = {}
    for a, b in hcmc:
        r = G.check_delivery_point(a, b)
        if not r.ok:
            reasons[r.reason] = reasons.get(r.reason, 0) + 1
    print(f"Lý do báo nhầm (công trình TP.HCM): {reasons or 'không có'}")


if __name__ == "__main__":
    main()
