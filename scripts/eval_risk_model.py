"""Thử nghiệm: cảnh báo trễ bằng hồi quy phân vị (machine learning) so với ngưỡng cố định 5 phút.

Hệ thống hiện tại báo `at_risk` khi (giờ đến dự kiến) cách deadline < 5 phút. Quy tắc này bỏ qua độ bất định:
ETA 40 phút sai số lớn hơn nhiều so với ETA 5 phút. Ở đây huấn luyện hồi quy phân vị (HistGradientBoosting,
loss=quantile) dự báo thời gian đến thực tế ở phân vị q (mặc định 0.85) từ đặc trưng có sẵn lúc nhận GPS
(ETA, quãng còn lại, tốc độ, giờ, số điểm còn lại). Cảnh báo khi giờ đến ở phân vị q vượt deadline.

Đánh giá chia theo CHUYẾN (GroupKFold) nên không rò rỉ. Dữ liệu: GPS mô phỏng của nhóm; thời gian đến thật lấy
từ chính GPS (xem eval_delay_warning.py). Chạy: python scripts/eval_risk_model.py --offline
"""
import argparse, os, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VN = timezone(timedelta(hours=7))
OFFSETS = [-5, -3, -1, 1, 3, 5, 10, 15]       # deadline = giờ tới thật + k phút; k<0 nghĩa là thật sự trễ


def vn_time(text):
    return datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(VN) if "+" in str(text) or str(text).endswith("Z") \
        else datetime.fromisoformat(str(text)).replace(tzinfo=VN)


def build_dataset(every, offline):
    if offline:
        os.environ["OSRM_BASE_URL"] = "http://127.0.0.1:9"
    os.environ.setdefault("OSRM_CACHE_TTL_S", "0")
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "src"), str(ROOT)]
    import logging
    logging.disable(logging.CRITICAL)
    import pandas as pd
    from app.services.realtime_eta_service import calculate_realtime_eta_and_risk
    base = ROOT / "gps_data"
    events = pd.read_csv(base / "simulated" / "stop_events.csv", encoding="utf-8-sig")
    orders = pd.read_csv(base / "processed" / "delivery_orders.csv", encoding="utf-8-sig")
    stops = events.merge(orders[["delivery_trip_id", "stop_seq", "dest_lat", "dest_lon", "delivery_deadline"]],
                         on=["delivery_trip_id", "stop_seq"], how="left")
    rows = []
    for f in sorted((base / "simulated" / "gps_scenarios").glob("S0*.csv")):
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
            last = None
            for _, row in g.iterrows():
                t = row["t"]
                if last is not None and (t - last).total_seconds() < every:
                    continue
                nxt = next((i for i, a in enumerate(arr) if a > t), None)
                if nxt is None:
                    break
                last = t
                rem = [{"lat": float(r.dest_lat), "lng": float(r.dest_lon)} for r in ts.iloc[nxt:].itertuples()]
                speed = None if pd.isna(row.get("speed_kmh")) else float(row["speed_kmh"])
                res = calculate_realtime_eta_and_risk(float(row["lat"]), float(row["lon"]), rem, speed, t.isoformat())
                rows.append({"scenario": scen, "trip": f"{scen}|{trip_id}", "eta": float(res["updated_eta_min"]),
                             "dist": float(res["remaining_distance_km"]), "speed": -1.0 if speed is None else speed,
                             "hour": t.hour + t.minute / 60, "n_rem": len(rem), "warn_slow": int(res["traffic_delay_warning"]),
                             "actual": (arr[nxt] - t).total_seconds() / 60.0})
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--every", type=int, default=60)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--q", type=float, default=0.85)
    ap.add_argument("--group", choices=["trip", "scenario"], default="trip",
                    help="đơn vị tách tập: trip (mặc định) hoặc scenario (khắt khe hơn: bỏ hẳn kịch bản khi kiểm tra)")
    ap.add_argument("--out", default=str(ROOT / "docs" / "report" / "danh_gia_mo_hinh_rui_ro.md"))
    args = ap.parse_args()
    import numpy as np, pandas as pd
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.model_selection import GroupKFold
    df = build_dataset(args.every, args.offline)
    feats = ["eta", "dist", "speed", "hour", "n_rem", "warn_slow"]
    q50 = np.zeros(len(df)); qhi = np.zeros(len(df))
    for tr, te in GroupKFold(5 if args.group == "trip" else df["scenario"].nunique()).split(df, groups=df[args.group if args.group == "scenario" else "trip"]):
        for q, out in ((0.5, q50), (args.q, qhi)):
            m = HistGradientBoostingRegressor(loss="quantile", quantile=q, max_depth=3, max_iter=150, learning_rate=0.06,
                                              min_samples_leaf=20, random_state=0)
            out[te] = m.fit(df.iloc[tr][feats], df.iloc[tr]["actual"]).predict(df.iloc[te][feats])
    qhi = np.maximum(qhi, df["eta"].to_numpy() * 0 + qhi)
    df["q50"], df["qhi"] = q50, qhi
    mae_eta = (df.eta - df.actual).abs().mean(); mae_q50 = (df.q50 - df.actual).abs().mean()
    cover = (df.actual <= df.qhi).mean()
    lines = [f"# Thử nghiệm cảnh báo trễ bằng hồi quy phân vị", "",
             f"Tách tập theo: {args.group}. Mẫu: {len(df)} lần nhận GPS từ {df.trip.nunique()} chuyến mô phỏng ({', '.join(sorted(df.scenario.unique()))}). Đường ETA: {'dự phòng (OSRM tắt)' if args.offline else 'như cấu hình'}.", "",
             "## A. Sai số ETA điểm (phút, đánh giá chéo theo chuyến)", "",
             "| Cách dự báo | MAE |", "|---|---|", f"| ETA hiện tại | {mae_eta:.2f} |", f"| Hồi quy phân vị q0.5 | {mae_q50:.2f} |", "",
             f"Phân vị q{args.q:g}: tỷ lệ thời gian đến thực tế ≤ dự báo = {cover:.3f} (mục tiêu {args.q:g}).", "",
             "## B. Cảnh báo với hạn thay đổi (hạn = giờ tới thật + k phút; k<0: thật sự trễ)", "",
             "Cảnh báo cố định: slack < 5 phút. Cảnh báo ML: giờ đến ở phân vị cao vượt hạn (slack_q = k + actual − q_hi < 0).", "",
             "| k (phút) | Thật sự trễ | Cố định: tỷ lệ báo | ML: tỷ lệ báo |", "|---|---|---|---|"]
    res = {}
    for k in OFFSETS:
        slack_fixed = k + df.actual - df.eta             # = deadline - (now + eta)
        slack_q = k + df.actual - df.qhi
        res[k] = ((slack_fixed < 5).mean(), (slack_q < 0).mean())
        lines.append(f"| {k:+d} | {'có' if k < 0 else 'không'} | {res[k][0]:.3f} | {res[k][1]:.3f} |")
    late_k = [k for k in OFFSETS if k < 0]; ok_k = [k for k in OFFSETS if k >= 0]
    rec_f = np.mean([res[k][0] for k in late_k]); rec_m = np.mean([res[k][1] for k in late_k])
    fa_f = np.mean([res[k][0] for k in ok_k]); fa_m = np.mean([res[k][1] for k in ok_k])
    lines += ["", f"Gộp: phát hiện trễ (recall) cố định {rec_f:.3f} so với ML {rec_m:.3f}; báo nhầm (k≥0) cố định {fa_f:.3f} so với ML {fa_m:.3f}.", ""]
    # so sánh công bằng: ngưỡng cố định thay đổi để báo nhầm tương đương ML
    from numpy import linspace
    best = None
    for b in linspace(-5, 30, 141):
        fa = np.mean([((k + df.actual - df.eta) < b).mean() for k in ok_k])
        if best is None or abs(fa - fa_m) < abs(best[1] - fa_m):
            best = (b, fa)
    rec_eq = np.mean([((k + df.actual - df.eta) < best[0]).mean() for k in late_k])
    lines += [f"Cùng mức báo nhầm ({best[1]:.3f}): ngưỡng cố định phải đặt {best[0]:.1f} phút mới đạt recall {rec_eq:.3f}; ML đạt {rec_m:.3f}.", "",
              "Lưu ý: dữ liệu là mô phỏng, ETA ở chế độ dự phòng; chưa phải dữ liệu đo thật.", ""]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
