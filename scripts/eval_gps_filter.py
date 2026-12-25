from __future__ import annotations

import argparse
import logging
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VN = timezone(timedelta(hours=7))
SAMPLE_EVERY_S = 60
EARLY_TOLERANCE_S = 60
GPS_ERROR_TYPES = {"outlier_jump", "zero_coord", "null_coord", "swapped_latlon", "duplicate_row",
                   "out_of_order", "speed_spike", "drift"}
MODES = {
    "baseline": {"GPS_OUTLIER_FILTER": "0", "STOP_ARRIVAL_DISAMBIGUATION": "0"},
    "loc_gps": {"GPS_OUTLIER_FILTER": "1", "STOP_ARRIVAL_DISAMBIGUATION": "0"},
    "loc_gps+phan_dinh": {"GPS_OUTLIER_FILTER": "1", "STOP_ARRIVAL_DISAMBIGUATION": "1"},
}


def _setup():
    os.environ["OSRM_BASE_URL"] = "http://127.0.0.1:9"
    os.environ.setdefault("OSRM_CACHE_TTL_S", "0")
    os.environ["TRIP_DB_PATH"] = ":memory:"
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]
    logging.disable(logging.CRITICAL)


def _vn(text: str) -> datetime:
    return datetime.fromisoformat(str(text)).replace(tzinfo=VN)


def _schema_ok(lat, lon, speed) -> bool:
    for v in (lat, lon):
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return False
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return False
    if speed is not None and not (0 <= speed <= 200):
        return False
    return True


def replay(mode: str):
    import pandas as pd
    os.environ.update(MODES[mode])
    from logistics.features.tracking.realtime_eta_service import calculate_realtime_eta_and_risk
    from logistics.features.tracking.trip_state_service import TripStateStore

    orders = pd.read_csv(ROOT / "gps_data" / "processed" / "delivery_orders.csv", encoding="utf-8-sig")
    stats = {"stops": 0, "early": 0, "missed": 0, "lag": [], "eta_err": [], "late_alarm": 0, "late_alarm_false": 0,
             "pings": 0, "anom_total": {}, "anom_in": {}, "clean_total": 0, "clean_rejected": 0,
             "by_scenario": {}}

    for f in sorted((ROOT / "gps_data" / "simulated" / "gps_scenarios").glob("S0*.csv")):
        gps = pd.read_csv(f, encoding="utf-8-sig")
        scen = gps["scenario_id"].iloc[0]
        sc = stats["by_scenario"].setdefault(scen, {"early": 0, "eta_err": []})
        for trip_id, g in gps.groupby("delivery_trip_id", sort=False):
            od = orders[orders.delivery_trip_id == trip_id].sort_values("stop_seq")
            truth = g.sort_values("seq")
            arrive = {}
            for r in truth[truth.phase.isin(["delivery", "long_stop"])].itertuples():
                arrive.setdefault(int(r.next_stop_seq), _vn(r.timestamp))
            stops = [{"order_id": r.order_id, "lat": float(r.dest_lat), "lng": float(r.dest_lon),
                      "deadline": _vn(r.delivery_deadline).isoformat(), "_seq": int(r.stop_seq)}
                     for r in od.itertuples()]
            true_arrival = {s["order_id"]: arrive.get(s["_seq"]) for s in stops}
            deadline = {s["order_id"]: _vn(s["deadline"][:19]) for s in stops}
            store = TripStateStore(":memory:")
            store.create_trip(f"{scen}|{trip_id}", "VH", {"lat": float(od.depot_lat.iloc[0]), "lng": float(od.depot_lon.iloc[0])},
                              [{k: v for k, v in s.items() if k != "_seq"} for s in stops])
            completed_at = {}
            last_sample = None
            for r in g.itertuples():
                lat = None if pd.isna(r.lat) else float(r.lat)
                lon = None if pd.isna(r.lon) else float(r.lon)
                speed = None if pd.isna(r.speed_kmh) else float(r.speed_kmh)
                is_anom = int(r.is_anomaly) == 1 and r.anomaly_type in GPS_ERROR_TYPES
                kind = r.anomaly_type if is_anom else None
                if is_anom:
                    stats["anom_total"][kind] = stats["anom_total"].get(kind, 0) + 1
                else:
                    stats["clean_total"] += 1
                t = _vn(r.timestamp)
                accepted = False
                if _schema_ok(lat, lon, speed):
                    try:
                        res = store.process_gps_ping(f"{scen}|{trip_id}", lat, lon, t.isoformat())
                        accepted = not res.get("ignored")
                    except ValueError:
                        accepted = False
                if is_anom and accepted:
                    stats["anom_in"][kind] = stats["anom_in"].get(kind, 0) + 1
                if not is_anom and not accepted:
                    stats["clean_rejected"] += 1
                if not accepted:
                    continue
                for oid in res.get("arrived_stops", []) + res["completed_stops"]:
                    completed_at.setdefault(oid, t)
                remaining = [s for s in res["trip"]["stops"] if s["status"] == "PENDING"]
                if not remaining or (last_sample is not None and (t - last_sample).total_seconds() < SAMPLE_EVERY_S):
                    continue
                last_sample = t
                eta = calculate_realtime_eta_and_risk(lat, lon, remaining, speed, t.isoformat())
                target = remaining[0]["order_id"]
                actual = true_arrival.get(target)
                if actual is None or actual < t:
                    continue
                stats["pings"] += 1
                err = abs((t + timedelta(minutes=eta["updated_eta_min"]) - actual).total_seconds()) / 60.0
                stats["eta_err"].append(err)
                sc["eta_err"].append(err)
                if eta["delay_risk"] == "late":
                    stats["late_alarm"] += 1
                    if actual <= deadline[target]:
                        stats["late_alarm_false"] += 1
            for oid, actual in true_arrival.items():
                if actual is None:
                    continue
                stats["stops"] += 1
                done = completed_at.get(oid)
                if done is None:
                    stats["missed"] += 1
                elif (actual - done).total_seconds() > EARLY_TOLERANCE_S:
                    stats["early"] += 1
                    sc["early"] += 1
                else:
                    stats["lag"].append((done - actual).total_seconds())
            store.close()
    return stats


def summarize(s):
    import statistics
    anom_total = sum(s["anom_total"].values())
    anom_in = sum(s["anom_in"].values())
    return {
        "early": s["early"], "stops": s["stops"], "missed": s["missed"],
        "lag_mean_s": statistics.mean(s["lag"]) if s["lag"] else float("nan"),
        "lag_max_s": max(s["lag"]) if s["lag"] else float("nan"),
        "eta_mae": statistics.mean(s["eta_err"]) if s["eta_err"] else float("nan"),
        "eta_p90": sorted(s["eta_err"])[int(0.9 * (len(s["eta_err"]) - 1))] if s["eta_err"] else float("nan"),
        "late_alarm": s["late_alarm"], "late_alarm_false": s["late_alarm_false"], "pings": s["pings"],
        "anom_in_rate": anom_in / anom_total if anom_total else float("nan"),
        "anom_in_by_type": {k: f"{s['anom_in'].get(k, 0)}/{v}" for k, v in sorted(s["anom_total"].items())},
        "clean_rejected_rate": s["clean_rejected"] / s["clean_total"] if s["clean_total"] else float("nan"),
        "clean_rejected": s["clean_rejected"], "clean_total": s["clean_total"],
        "by_scenario": {k: (v["early"], statistics.mean(v["eta_err"]) if v["eta_err"] else float("nan"))
                        for k, v in s["by_scenario"].items()},
    }


def main():
    ap = argparse.ArgumentParser(description="Đo ảnh hưởng của GPS lỗi lên luồng nhận GPS thật của hệ thống (POST /api/v1/gps/ingest).")
    ap.add_argument("--only", choices=list(MODES), help="chỉ chạy một chế độ")
    args = ap.parse_args()
    _setup()
    modes = [args.only] if args.only else list(MODES)
    out = {m: summarize(replay(m)) for m in modes}
    for m, r in out.items():
        print(f"== Chế độ: {m}")
        print(f"  Giao sớm giả: {r['early']}/{r['stops']} điểm (bỏ sót {r['missed']}); "
              f"độ trễ ghi nhận giao (các điểm còn lại): TB {r['lag_mean_s']:.0f}s, max {r['lag_max_s']:.0f}s")
        print(f"  MAE ETA: {r['eta_mae']:.2f} phút (p90 {r['eta_p90']:.2f}) trên {r['pings']} lần lấy mẫu")
        print(f"  Báo 'late': {r['late_alarm']} lần, trong đó nhầm (thực tế kịp hạn): {r['late_alarm_false']}")
        print(f"  Điểm GPS lỗi lọt vào hệ thống: {r['anom_in_rate']:.3f}  {r['anom_in_by_type']}")
        print(f"  Điểm tốt/sự kiện thật bị loại nhầm: {r['clean_rejected']}/{r['clean_total']} ({r['clean_rejected_rate']:.4f})")
        print("  Theo kịch bản (giao sớm giả, MAE ETA): " +
              ", ".join(f"{k}: ({e}, {mae:.2f})" for k, (e, mae) in sorted(r["by_scenario"].items())))
    return out


if __name__ == "__main__":
    main()
