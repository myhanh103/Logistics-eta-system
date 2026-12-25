from __future__ import annotations

import argparse
import os
import sys
from datetime import timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gps_filter as G  # noqa: E402

MODES = {
    "hien_tai": {"ETA_SERVICE_TIME": "0"},
    "phuc_vu": {"ETA_SERVICE_TIME": "1"},
    "phuc_vu+nhip": {"ETA_SERVICE_TIME": "1"},
}
AT_RISK_BUFFER_MIN = 5.0


def _truth_risk(actual, deadline):
    slack = (deadline - actual).total_seconds() / 60.0
    return "late" if slack < 0 else "at_risk" if slack < AT_RISK_BUFFER_MIN else "on_time"


def replay(mode: str):
    import pandas as pd
    os.environ.update({"GPS_OUTLIER_FILTER": "1", "STOP_ARRIVAL_DISAMBIGUATION": "1", **MODES[mode]})
    from logistics.features.tracking.realtime_eta_service import (
        calculate_realtime_eta_and_risk, observed_fallback_speed_kmh,
    )
    from logistics.features.tracking.trip_state_service import TripStateStore, apply_stop_outcome, last_completed_stop

    orders = pd.read_csv(G.ROOT / "gps_data" / "processed" / "delivery_orders.csv", encoding="utf-8-sig")
    rows = []
    for f in sorted((G.ROOT / "gps_data" / "simulated" / "gps_scenarios").glob("S0*.csv")):
        gps = pd.read_csv(f, encoding="utf-8-sig")
        scen = gps["scenario_id"].iloc[0]
        for trip_id, g in gps.groupby("delivery_trip_id", sort=False):
            od = orders[orders.delivery_trip_id == trip_id].sort_values("stop_seq")
            truth = g.sort_values("seq")
            arrive = {}
            for r in truth[truth.phase.isin(["delivery", "long_stop"])].itertuples():
                arrive.setdefault(int(r.next_stop_seq), G._vn(r.timestamp))
            stops = [{"order_id": r.order_id, "lat": float(r.dest_lat), "lng": float(r.dest_lon),
                      "deadline": G._vn(r.delivery_deadline).isoformat(), "service_s": float(r.service_time_s)}
                     for r in od.itertuples()]
            true_arrival = {s["order_id"]: arrive.get(int(r.stop_seq)) for s, r in zip(stops, od.itertuples())}
            deadline = {s["order_id"]: G._vn(s["deadline"][:19]) for s in stops}
            tid = f"{scen}|{trip_id}"
            store = TripStateStore(":memory:")
            store.create_trip(tid, "VH", {"lat": float(od.depot_lat.iloc[0]), "lng": float(od.depot_lon.iloc[0])}, stops)
            last = None
            for r in g.itertuples():
                lat = None if pd.isna(r.lat) else float(r.lat)
                lon = None if pd.isna(r.lon) else float(r.lon)
                speed = None if pd.isna(r.speed_kmh) else float(r.speed_kmh)
                if not G._schema_ok(lat, lon, speed):
                    continue
                t = G._vn(r.timestamp)
                try:
                    res = store.process_gps_ping(tid, lat, lon, t.isoformat())
                except ValueError:
                    continue
                if res.get("ignored"):
                    continue
                trip = res["trip"]
                if res["arrived_stops"]:
                    for s in trip["stops"]:
                        if s["status"] == "ARRIVED":
                            apply_stop_outcome(trip, s["order_id"], "COMPLETED", s["arrived_at"])
                    store.save(trip)
                remaining = [s for s in trip["stops"] if s["status"] == "PENDING"]
                if not remaining or (last is not None and (t - last).total_seconds() < G.SAMPLE_EVERY_S):
                    continue
                last = t
                pace = observed_fallback_speed_kmh(trip) if mode.endswith("+nhip") else None
                eta = calculate_realtime_eta_and_risk(lat, lon, remaining, speed, t.isoformat(),
                                                      last_completed_stop=last_completed_stop(trip),
                                                      fallback_speed_kmh=pace)
                for which, stop, minutes in (("next", remaining[0], eta["updated_eta_min"]),
                                             ("last", remaining[-1], eta["eta_to_last_stop_min"])):
                    actual = true_arrival.get(stop["order_id"])
                    if actual is None or actual < t:
                        continue
                    err = ((t + timedelta(minutes=minutes)) - actual).total_seconds() / 60.0
                    row = {"scenario": scen, "trip": tid, "which": which, "err": err}
                    if which == "next":
                        row["risk_ok"] = eta["delay_risk"] == _truth_risk(actual, deadline[stop["order_id"]])
                        row["truth_late"] = actual > deadline[stop["order_id"]]
                        row["pred_late"] = eta["delay_risk"] == "late"
                    rows.append(row)
            store.close()
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description="Đo ETA có tính thời gian giao hàng tại điểm (app/services/realtime_eta_service.py, 12/2026).")
    ap.add_argument("--bootstrap", type=int, default=0)
    args = ap.parse_args()
    G._setup()
    out = {m: replay(m) for m in MODES}
    print("| Chế độ | ETA điểm tiếp theo: MAE (sai lệch TB) | ETA điểm cuối: MAE (sai lệch TB) | Mức rủi ro đúng | "
          "Bắt được trễ thật | Báo 'late' nhầm |")
    print("|---|---|---|---|---|---|")
    for m, df in out.items():
        n, l = df[df.which == "next"], df[df.which == "last"]
        late = n[n.truth_late]
        false_late = n[n.pred_late & ~n.truth_late]
        print(f"| {m} | {n.err.abs().mean():.2f} ({n.err.mean():+.2f}) | {l.err.abs().mean():.2f} ({l.err.mean():+.2f}) | "
              f"{n.risk_ok.mean():.3f} | {late.pred_late.mean():.3f} | {len(false_late)}/{int(n.pred_late.sum())} |")
    print("\nMAE theo kịch bản (tiếp theo / cuối):")
    for m, df in out.items():
        parts = []
        for scen, d in df.groupby("scenario"):
            parts.append(f"{scen}: {d[d.which == 'next'].err.abs().mean():.2f}/{d[d.which == 'last'].err.abs().mean():.2f}")
        print(f"  {m}: " + ", ".join(parts))
    if args.bootstrap:
        rng = np.random.default_rng(0)
        trips = out["hien_tai"].trip.unique()
        for m, ref in (("phuc_vu", "hien_tai"), ("phuc_vu+nhip", "phuc_vu")):
            base, new = out[ref], out[m]
            for which in ("next", "last"):
                b = base[base.which == which].groupby("trip").err.apply(lambda e: e.abs().to_numpy())
                c = new[new.which == which].groupby("trip").err.apply(lambda e: e.abs().to_numpy())
                diffs = []
                for _ in range(args.bootstrap):
                    pick = rng.choice(trips, len(trips))
                    bb = np.concatenate([b[t] for t in pick if t in b.index])
                    cc = np.concatenate([c[t] for t in pick if t in c.index])
                    diffs.append(cc.mean() - bb.mean())
                lo, hi = np.percentile(diffs, [2.5, 97.5])
                print(f"bootstrap {m} - {ref}, MAE {which}: {np.mean(diffs):+.2f}  KTC95% [{lo:+.2f}, {hi:+.2f}]")
    return out


if __name__ == "__main__":
    main()
