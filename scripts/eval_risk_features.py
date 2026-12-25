from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_risk_model as base  # noqa: E402

BASE = ["eta", "dist", "speed", "hour", "n_rem", "warn_slow"]
B1 = ["stationary_min", "speed_5m_kmh", "off_route_m"]
B2 = ["road_dist_m", "road_rank"]
ROAD_RANK = {"motorway": 5, "trunk": 4, "primary": 3, "secondary": 2, "tertiary": 1, "minor": 0}


class Roads:
    Z = 13

    def __init__(self, path):
        d = json.loads(gzip.decompress(Path(path).read_bytes()))
        self.t = {}
        for key, v in d["tiles"].items():
            segs, rank = [], []
            for r in v["roads"]:
                if r["class"] not in ROAD_RANK:
                    continue
                L = r["line"]
                segs += [(a[0], a[1], b[0], b[1]) for a, b in zip(L, L[1:])]
                rank += [ROAD_RANK[r["class"]]] * (len(L) - 1)
            if segs:
                self.t[key] = (np.asarray(segs, float), np.asarray(rank))

    def nearest(self, lat, lon):
        n = 2 ** self.Z
        fx = (lon + 180) / 360 * n
        fy = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
        e = self.t.get(f"{int(fx)}/{int(fy)}")
        if e is None:
            return float("nan"), -1
        px, py = (fx - int(fx)) * 4096, (fy - int(fy)) * 4096
        S, R = e
        dx, dy = S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]
        L2 = dx * dx + dy * dy
        t = np.clip(np.where(L2 > 0, ((px - S[:, 0]) * dx + (py - S[:, 1]) * dy) / np.where(L2 > 0, L2, 1.0), 0.0), 0.0, 1.0)
        d = np.hypot(px - (S[:, 0] + t * dx), py - (S[:, 1] + t * dy))
        i = int(np.argmin(d))
        m_per_px = math.cos(math.radians(lat)) * 2 * math.pi * 6378137 / (n * 4096)
        return float(d[i] * m_per_px), int(R[i])


def build_dataset(every, offline, roads: Roads | None, service_time: bool = True, pace: bool = True):
    os.environ["ETA_SERVICE_TIME"] = "1" if service_time else "0"
    if offline:
        os.environ["OSRM_BASE_URL"] = "http://127.0.0.1:9"
    os.environ.setdefault("OSRM_CACHE_TTL_S", "0")
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]
    import logging
    logging.disable(logging.CRITICAL)
    import pandas as pd
    from logistics.features.tracking.realtime_eta_service import (
        calculate_realtime_eta_and_risk, haversine_km, observed_fallback_speed_kmh,
    )
    from logistics.features.tracking.stop_rules import STOP_ARRIVAL_RADIUS_M
    from logistics.features.tracking.risk_model.preprocessing import gps_history_features
    vn_time = base.vn_time
    gdir = ROOT / "gps_data"
    events = pd.read_csv(gdir / "simulated" / "stop_events.csv", encoding="utf-8-sig")
    orders = pd.read_csv(gdir / "processed" / "delivery_orders.csv", encoding="utf-8-sig")
    stops = events.merge(orders[["delivery_trip_id", "stop_seq", "dest_lat", "dest_lon", "delivery_deadline",
                                 "service_time_s", "depot_lat", "depot_lon"]],
                         on=["delivery_trip_id", "stop_seq"], how="left")
    main = pd.read_csv(gdir / "simulated" / "gps_simulated.csv", encoding="utf-8-sig")
    planned = {tid: list(zip(g.sort_values("seq").true_lat, g.sort_values("seq").true_lon))
               for tid, g in main.groupby("delivery_trip_id")}
    rows = []
    for f in sorted((gdir / "simulated" / "gps_scenarios").glob("S0*.csv")):
        gps = pd.read_csv(f, encoding="utf-8-sig")
        scen = gps["scenario_id"].iloc[0]
        for trip_id, g in gps.groupby("delivery_trip_id"):
            ts = stops[stops.delivery_trip_id == trip_id].sort_values("stop_seq").reset_index(drop=True)
            if ts.empty:
                continue
            dwell = g.sort_values("seq")
            dwell = dwell[dwell.phase.isin(["delivery", "long_stop"])]
            first = {}
            for r in dwell.itertuples():
                first.setdefault(int(r.next_stop_seq), vn_time(r.timestamp))
            keep = []
            for r in ts.itertuples():
                if int(r.stop_seq) not in first:
                    break
                keep.append(r.Index)
            ts = ts.loc[keep].reset_index(drop=True)
            if ts.empty:
                continue
            arr = [first[int(q)] for q in ts["stop_seq"]]
            g = g.dropna(subset=["lat", "lon"])
            g = g[(g.lat != 0) & (g.lon != 0) & (g.lat.abs() <= 90) & (g.lon.abs() <= 180)].copy()
            g["t"] = g["timestamp"].map(vn_time)
            g = g.sort_values("t")
            hist = []
            plan = planned.get(trip_id, [])
            last = None
            depot = {"lat": float(ts.depot_lat.iloc[0]), "lng": float(ts.depot_lon.iloc[0])}
            departed = None
            for _, row in g.iterrows():
                t = row["t"]
                lat, lon = float(row["lat"]), float(row["lon"])
                hist.append((t, lat, lon))
                if departed is None and haversine_km(lat, lon, depot["lat"], depot["lng"]) * 1000 > STOP_ARRIVAL_RADIUS_M:
                    departed = t
                if last is not None and (t - last).total_seconds() < every:
                    continue
                nxt = next((i for i, a in enumerate(arr) if a > t), None)
                if nxt is None:
                    break
                last = t
                rem = [{"lat": float(r.dest_lat), "lng": float(r.dest_lon), "service_s": float(r.service_time_s)}
                       for r in ts.iloc[nxt:].itertuples()]
                prev = None
                if nxt > 0:
                    pr = ts.iloc[nxt - 1]
                    prev = {"lat": float(pr.dest_lat), "lng": float(pr.dest_lon), "service_s": float(pr.service_time_s),
                            "completed_at": arr[nxt - 1].isoformat()}
                speed = None if pd.isna(row.get("speed_kmh")) else float(row["speed_kmh"])
                fb = None
                if pace and departed is not None:
                    done = [{"lat": float(r.dest_lat), "lng": float(r.dest_lon), "service_s": float(r.service_time_s),
                             "status": "COMPLETED", "completed_at": arr[i].isoformat()}
                            for i, r in enumerate(ts.iloc[:nxt].itertuples())]
                    fb = observed_fallback_speed_kmh({"depot": depot, "departed_at": departed.isoformat(), "stops": done})
                res = calculate_realtime_eta_and_risk(lat, lon, rem, speed, t.isoformat(), last_completed_stop=prev,
                                                      fallback_speed_kmh=fb)
                feat = gps_history_features(hist, lat, lon, t, plan)
                if roads is not None:
                    feat["road_dist_m"], feat["road_rank"] = roads.nearest(lat, lon)
                rows.append({"scenario": scen, "trip": f"{scen}|{trip_id}", "eta": float(res["updated_eta_min"]),
                             "dist": float(res["remaining_distance_km"]), "speed": -1.0 if speed is None else speed,
                             "hour": t.hour + t.minute / 60, "n_rem": len(rem), "warn_slow": int(res["traffic_delay_warning"]),
                             "actual": (arr[nxt] - t).total_seconds() / 60.0, **feat})
    return pd.DataFrame(rows)


def predict_cv(df, feats, group, q):
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.model_selection import GroupKFold
    q50 = np.zeros(len(df)); qhi = np.zeros(len(df))
    groups = df["scenario" if group == "scenario" else "trip"]
    for tr, te in GroupKFold(5 if group == "trip" else df["scenario"].nunique()).split(df, groups=groups):
        for qq, out in ((0.5, q50), (q, qhi)):
            m = HistGradientBoostingRegressor(loss="quantile", quantile=qq, max_depth=3, max_iter=150, learning_rate=0.06,
                                              min_samples_leaf=20, random_state=0)
            out[te] = m.fit(df.iloc[tr][feats], df.iloc[tr]["actual"]).predict(df.iloc[te][feats])
    return q50, qhi


def _warn_metrics(actual, q50, qhi):
    late_k = [k for k in base.OFFSETS if k < 0]
    ok_k = [k for k in base.OFFSETS if k >= 0]
    return (float(np.mean(np.abs(q50 - actual))),
            float(np.mean([((k + actual - qhi) < 0).mean() for k in late_k])),
            float(np.mean([((k + actual - qhi) < 0).mean() for k in ok_k])))


def bootstrap_diff(df, feats_a, feats_b, group, q, n=2000, seed=0):
    pa, pb = predict_cv(df, feats_a, group, q), predict_cv(df, feats_b, group, q)
    actual = df["actual"].to_numpy()
    trips = df["trip"].unique()
    idx_of = {t: np.where(df["trip"].to_numpy() == t)[0] for t in trips}
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(n):
        idx = np.concatenate([idx_of[t] for t in rng.choice(trips, len(trips))])
        ma = _warn_metrics(actual[idx], pa[0][idx], pa[1][idx])
        mb = _warn_metrics(actual[idx], pb[0][idx], pb[1][idx])
        diffs.append([b - a for a, b in zip(ma, mb)])
    d = np.asarray(diffs)
    return {name: (float(d[:, i].mean()), *np.percentile(d[:, i], [2.5, 97.5]))
            for i, name in enumerate(["mae_q50", "recall", "false_alarm"])}


def evaluate(df, feats, group, q):
    q50, qhi = predict_cv(df, feats, group, q)
    mae = float(np.mean(np.abs(q50 - df.actual)))
    cover = float(np.mean(df.actual <= qhi))
    late_k = [k for k in base.OFFSETS if k < 0]
    ok_k = [k for k in base.OFFSETS if k >= 0]
    rec = float(np.mean([((k + df.actual - qhi) < 0).mean() for k in late_k]))
    fa = float(np.mean([((k + df.actual - qhi) < 0).mean() for k in ok_k]))
    return {"mae_q50": mae, "coverage": cover, "recall": rec, "false_alarm": fa}


def main():
    ap = argparse.ArgumentParser(description="Thử thêm đặc trưng cho mô hình cảnh báo trễ (hồi quy phân vị) so với bộ đặc trưng hiện tại.")
    ap.add_argument("--every", type=int, default=60)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--q", type=float, default=0.85)
    ap.add_argument("--roads", type=Path, help="roads_hcmc_z13.json.gz (bỏ trống: không thử B2)")
    ap.add_argument("--bootstrap", type=int, default=0, help="số lần bootstrap theo chuyến cho chênh lệch base+B1 - base")
    ap.add_argument("--no-service-time", action="store_true",
                    help="ETA cách cũ, không tính thời gian giao tại điểm (tái hiện số liệu trước 12/2026)")
    ap.add_argument("--no-pace", action="store_true",
                    help="tốc độ dự phòng cố định 25 km/h (tái hiện số liệu trước khi có nhịp chạy theo chuyến)")
    args = ap.parse_args()
    roads = Roads(args.roads) if args.roads else None
    df = build_dataset(args.every, args.offline, roads, service_time=not args.no_service_time, pace=not args.no_pace)
    sets = {"base": BASE, "base+B1": BASE + B1}
    if roads is not None:
        sets.update({"base+B2": BASE + B2, "base+B1+B2": BASE + B1 + B2})
    print(f"Mẫu: {len(df)} từ {df.trip.nunique()} chuyến")
    for group in ("trip", "scenario"):
        print(f"\n== Tách tập theo {group}")
        print("| Bộ đặc trưng | MAE q0.5 (phút) | Phủ q0.85 | Recall trễ | Báo nhầm |")
        print("|---|---|---|---|---|")
        for name, feats in sets.items():
            r = evaluate(df, feats, group, args.q)
            print(f"| {name} | {r['mae_q50']:.2f} | {r['coverage']:.3f} | {r['recall']:.3f} | {r['false_alarm']:.3f} |")
        if args.bootstrap:
            for metric, (mean, lo, hi) in bootstrap_diff(df, BASE, BASE + B1, group, args.q, args.bootstrap).items():
                print(f"  bootstrap B1 - base, {metric}: {mean:+.3f}  KTC95% [{lo:+.3f}, {hi:+.3f}]")


if __name__ == "__main__":
    main()
