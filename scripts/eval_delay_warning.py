"""Đánh giá ETA và cảnh báo nguy cơ trễ hạn trên 30 chuyến GPS mô phỏng (6 kịch bản S01-S06).

Cách làm: phát lại GPS của từng chuyến, cứ mỗi --every giây lấy một ping, gọi ĐÚNG hàm tính ETA của hệ thống
(`calculate_realtime_eta_and_risk`) với các điểm giao chưa tới, rồi so với thời điểm xe tới điểm kế tiếp THẬT.
Giờ tới thật lấy từ chính GPS của kịch bản (dòng đầu tiên có phase = delivery/long_stop tại mỗi điểm), vì các
kịch bản bất thường (dừng lâu, kẹt xe...) làm đổi giờ tới so với `stop_events.csv` của chuyến gốc.

  A. ETA: sai số (phút) giữa ETA dự báo và thời gian tới thật, theo kịch bản và theo khoảng cách thời gian còn lại.
  B. Cảnh báo với hạn giao THẬT (window_end): ít ca trễ thật nên chỉ mang tính tham khảo.
  C. Cảnh báo với hạn giao THAY ĐỔI (phân tích độ nhạy): đặt hạn = giờ tới thật + k phút (k<0: thật sự trễ).
     Đây là kịch bản giả định, dùng để đo precision/recall/F1 và tỉ lệ BỎ SÓT trễ khi dữ liệu thật quá ít ca trễ.

Chạy (từ thư mục gốc repo):
    python scripts/eval_delay_warning.py --offline          # OSRM tắt: đo đường ETA dự phòng
    OSRM_BASE_URL=http://localhost:5000 python scripts/eval_delay_warning.py   # OSRM thật: đo đường ML
Kết quả: docs/report/danh_gia_canh_bao_tre.md và .csv. Cột `source` cho biết ETA lấy từ nguồn nào.
Lưu ý: GPS mô phỏng dùng hình học tổng hợp (geometry_source=synthetic), không bám đường thật của OSRM.
"""

from __future__ import annotations

import argparse
import os
import sys

# Script in báo cáo tiếng Việt (có dấu) ra stdout. Trên Windows, console mặc định dùng codepage
# cp1252/charmap (không phải UTF-8) nên print() có thể ném UnicodeEncodeError với ký tự có dấu
# (vd. "Đ"). Ép stdout/stderr sang UTF-8 ngay từ đầu để chạy nhất quán trên mọi hệ điều hành.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VN = timezone(timedelta(hours=7))
OFFSETS = (-15, -10, -5, -2, 2, 5, 10, 15)   # phút: hạn = giờ tới thật + k
BUCKETS = ((0, 5), (5, 15), (15, 1e9))        # khoảng thời gian còn lại tới điểm kế (phút)


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--every", type=int, default=60, help="lấy một ping mỗi N giây (mặc định 60)")
    ap.add_argument("--offline", action="store_true", help="đặt OSRM_BASE_URL tới cổng chết để đo đường ETA dự phòng")
    ap.add_argument("--out", default=str(ROOT / "docs" / "report"), help="thư mục xuất kết quả")
    return ap.parse_args()


def vn_time(text: str) -> datetime:
    return datetime.strptime(str(text)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=VN)


def prf(tp: int, fp: int, fn: int):
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    f = 2 * p * r / (p + r) if p == p and r == r and p + r else float("nan")
    return p, r, f


def fmt(x, nd=2):
    return "–" if x != x else f"{x:.{nd}f}"


def main():
    args = parse_args()
    if args.offline:
        os.environ["OSRM_BASE_URL"] = "http://127.0.0.1:9"
        # Cổng chết nên không trả lời. Trước đây chỉ rút ngắn timeout (2s) rồi để mỗi điểm GPS tự
        # kết nối thật tới cổng chết này — nhưng có môi trường (vd. Windows CI runner) không từ chối
        # kết nối tới cổng đóng ngay lập tức như Linux, nên dù mỗi lần chờ "chỉ" 2s, nhân với hàng
        # trăm điểm GPS lấy mẫu (30 chuyến x nhiều ping) vẫn vượt xa thời gian cho phép của test.
        # Root cause thật sự: không nên tốn thời gian chờ mạng thật cho một lượt gọi CHẮC CHẮN lỗi
        # (đó là cả mục đích của --offline). Nên chặn hẳn ở tầng gọi OSRM, trả lỗi kết nối ngay lập
        # tức, không mở socket — vừa đúng với hành vi "OSRM không phản hồi" cần đo, vừa không phụ
        # thuộc vào tốc độ từ chối kết nối khác nhau giữa các hệ điều hành.
        os.environ.setdefault("OSRM_TIMEOUT_S", "2")
    os.environ.setdefault("OSRM_CACHE_TTL_S", "0")
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "src"), str(ROOT)]
    import logging
    logging.disable(logging.CRITICAL)
    import pandas as pd
    import requests

    if args.offline:
        from osm.routing import osrm_cache, route_service

        def _offline_osrm_get(url, params=None, timeout=10):
            raise requests.exceptions.ConnectionError(
                "Mô phỏng OSRM không phản hồi (--offline): không mở kết nối mạng thật."
            )

        # route_service.py làm `from osm.routing.osrm_cache import osrm_get`, nên patch cả 2 chỗ:
        # module gốc (để ai import lại sau này cũng thấy) và tên đã bind sẵn trong route_service.
        osrm_cache.osrm_get = _offline_osrm_get
        route_service.osrm_get = _offline_osrm_get

    from app.services.realtime_eta_service import AT_RISK_BUFFER_MIN, _delay_risk, calculate_realtime_eta_and_risk

    base = ROOT / "gps_data"
    events = pd.read_csv(base / "simulated" / "stop_events.csv", encoding="utf-8-sig")
    orders = pd.read_csv(base / "processed" / "delivery_orders.csv", encoding="utf-8-sig")
    stops = events.merge(orders[["delivery_trip_id", "stop_seq", "dest_lat", "dest_lon", "delivery_deadline"]],
                         on=["delivery_trip_id", "stop_seq"], how="left")
    scen_files = sorted((base / "simulated" / "gps_scenarios").glob("S0*.csv"))

    eta_rows, warn_real, warn_cf = [], [], []
    for f in scen_files:
        gps = pd.read_csv(f, encoding="utf-8-sig")
        scen = gps["scenario_id"].iloc[0]
        for trip_id, g in gps.groupby("delivery_trip_id"):
            trip_stops = stops[stops.delivery_trip_id == trip_id].sort_values("stop_seq").reset_index(drop=True)
            if trip_stops.empty:
                continue
            gs = g.sort_values("seq")
            dwell = gs[gs.phase.isin(["delivery", "long_stop"])]
            first_arrival = {}
            for r in dwell.itertuples():
                first_arrival.setdefault(int(r.next_stop_seq), vn_time(r.timestamp))
            keep = []                                           # chỉ giữ các điểm có giờ tới đo được, theo thứ tự
            for r in trip_stops.itertuples():
                if int(r.stop_seq) not in first_arrival:
                    break
                keep.append(r.Index)
            trip_stops = trip_stops.loc[keep].reset_index(drop=True)
            if trip_stops.empty:
                continue
            arrivals = [first_arrival[int(q)] for q in trip_stops["stop_seq"]]
            g = g.dropna(subset=["lat", "lon"])
            g = g[(g.lat != 0) & (g.lon != 0) & (g.lat.abs() <= 90) & (g.lon.abs() <= 180)].copy()  # API từ chối tọa độ rỗng/0/ngoài miền (S06)
            g["t"] = g["timestamp"].map(vn_time)
            g = g.sort_values("t")
            last_taken = None
            for _, row in g.iterrows():
                t = row["t"]
                if last_taken is not None and (t - last_taken).total_seconds() < args.every:
                    continue
                nxt = next((i for i, a in enumerate(arrivals) if a > t), None)
                if nxt is None:
                    break
                last_taken = t
                remaining = [{"order_id": f"{trip_id}-{int(r.stop_seq)}",
                              "lat": float(r.dest_lat), "lng": float(r.dest_lon),
                              "deadline": vn_time(r.delivery_deadline).isoformat()}
                             for r in trip_stops.iloc[nxt:].itertuples()]
                speed = None if pd.isna(row.get("speed_kmh")) else float(row["speed_kmh"])
                res = calculate_realtime_eta_and_risk(float(row["lat"]), float(row["lon"]), remaining, speed, t.isoformat())
                eta = float(res["updated_eta_min"])
                actual_min = (arrivals[nxt] - t).total_seconds() / 60.0
                eta_rows.append({"scenario": scen, "trip": f"{scen}|{trip_id}", "source": res["source"], "eta_min": eta,
                                 "actual_min": actual_min, "err_min": eta - actual_min})
                # B. hạn thật
                deadline_real = vn_time(trip_stops.loc[nxt, "delivery_deadline"])
                late_true = arrivals[nxt] > deadline_real
                warn_real.append({"scenario": scen, "stop_key": f"{scen}|{trip_id}|{nxt}", "actual_min": actual_min, "true_late": bool(late_true),
                                  "risk": res["delay_risk"]})
                # C. hạn thay đổi (độ nhạy)
                for k in OFFSETS:
                    dl = (arrivals[nxt] + timedelta(minutes=k)).isoformat()
                    warn_cf.append({"scenario": scen, "offset": k, "actual_min": actual_min, "true_late": k < 0,
                                    "risk": _delay_risk(eta, t, dl)})

    eta_df, real_df, cf_df = map(pd.DataFrame, (eta_rows, warn_real, warn_cf))

    def bucket(x):
        for lo, hi in BUCKETS:
            if lo <= x < hi:
                return f"{lo}-{int(hi)}" if hi < 1e9 else f"≥{lo}"
        return "?"

    for d in (eta_df, real_df, cf_df):
        d["bucket"] = d["actual_min"].map(bucket)

    lines = ["# Đánh giá ETA và cảnh báo trễ hạn trên kịch bản GPS mô phỏng", ""]
    lines.append(f"Dữ liệu: {len(scen_files)} kịch bản, {eta_df['trip'].nunique()} chuyến, {len(eta_df)} mẫu ping (mỗi {args.every} giây). "
                 f"Nguồn ETA: {dict(Counter(eta_df['source']))}.")
    lines.append("Lưu ý: GPS là mô phỏng với hình học tổng hợp; giờ tới thật đo từ chính GPS của kịch bản; 'trễ thật' = xe tới điểm giao sau hạn giao. "
                 "Nếu nguồn ETA không phải ML (ML_ROUTE_ETA) thì kết quả chưa phản ánh mô hình học máy.")
    lines += ["", "## A. Sai số ETA (ETA dự báo − thời gian tới thật, phút)", "",
              "| Nhóm | Mẫu | MAE | Sai số trung bình (âm = báo sớm) | % sai số ≤ 5 phút |", "|---|---|---|---|---|"]

    def eta_line(name, d):
        e = d["err_min"]
        return f"| {name} | {len(d)} | {e.abs().mean():.2f} | {e.mean():+.2f} | {100 * (e.abs() <= 5).mean():.1f} |"

    lines.append(eta_line("Tất cả", eta_df))
    for sc, d in eta_df.groupby("scenario"):
        lines.append(eta_line(sc, d))
    for b in ("0-5", "5-15", "≥15"):
        d = eta_df[eta_df.bucket == b]
        if len(d):
            lines.append(eta_line(f"còn {b} phút tới điểm kế", d))

    lines += ["", "## B. Cảnh báo với hạn giao thật", ""]
    pos = int(real_df.true_late.sum())
    late_stops = real_df[real_df.true_late].stop_key.nunique()
    all_stops = real_df.stop_key.nunique()
    lines.append(f"Số mẫu: {len(real_df)}; mẫu thuộc điểm giao trễ thật: {pos} ({100 * pos / max(len(real_df), 1):.1f}%). "
                 f"Nhưng các mẫu của cùng một điểm giao tương quan mạnh: chỉ có **{late_stops} điểm giao trễ thật trên {all_stops} điểm**, "
                 "nên kết quả chỉ mang tính tham khảo; xem phần C để so sánh ổn định hơn.")
    lines += ["", "| Mức cảnh báo coi là 'cảnh báo' | TP | FP | FN | TN | Precision | Recall | F1 |", "|---|---|---|---|---|---|---|---|"]
    for label, warn_set in (("late", {"late"}), ("late hoặc at_risk", {"late", "at_risk"})):
        pred = real_df.risk.isin(warn_set)
        tp, fp = int((pred & real_df.true_late).sum()), int((pred & ~real_df.true_late).sum())
        fn, tn = int((~pred & real_df.true_late).sum()), int((~pred & ~real_df.true_late).sum())
        p, r, f1 = prf(tp, fp, fn)
        lines.append(f"| {label} | {tp} | {fp} | {fn} | {tn} | {fmt(p)} | {fmt(r)} | {fmt(f1)} |")

    lines += ["", "## C. Độ nhạy: hạn = giờ tới thật + k phút (k < 0: thật sự trễ; k > 0: đúng hạn)", "",
              "Cảnh báo = `late` hoặc `at_risk`. Với k < 0 đo **bỏ sót** (1 − Recall); với k > 0 đo **báo nhầm** "
              "(tỉ lệ cảnh báo trong các mẫu thật ra đúng hạn). "
              f"Hệ thống đặt `at_risk` khi dư địa < {AT_RISK_BUFFER_MIN:g} phút, nên hạn sát giờ tới thật (k nhỏ dương) bị cảnh báo là do thiết kế, không phải lỗi.", "",
              "| k (phút) | Mẫu | Tỉ lệ có cảnh báo | Ý nghĩa |", "|---|---|---|---|"]
    csv_rows = []
    for k in OFFSETS:
        d = cf_df[cf_df.offset == k]
        warn_rate = d.risk.isin({"late", "at_risk"}).mean()
        meaning = f"Recall = {warn_rate:.2f}, bỏ sót {1 - warn_rate:.2f}" if k < 0 else f"báo nhầm {warn_rate:.2f}"
        lines.append(f"| {k:+d} | {len(d)} | {warn_rate:.2f} | {meaning} |")
        csv_rows.append({"offset_min": k, "n": len(d), "warn_rate": warn_rate})
    d = cf_df
    pred = d.risk.isin({"late", "at_risk"})
    tp, fp, fn = int((pred & d.true_late).sum()), int((pred & ~d.true_late).sum()), int((~pred & d.true_late).sum())
    p, r, f1 = prf(tp, fp, fn)
    lines += ["", f"Gộp mọi k (nửa trễ, nửa đúng hạn theo cách dựng): Precision **{fmt(p)}**, Recall **{fmt(r)}**, F1 **{fmt(f1)}**. "
              "Các số này phụ thuộc cách chọn tập k nên dùng để so sánh giữa các phiên bản hệ thống, không phải xác suất ngoài thực tế."]

    lines += ["", "Bỏ sót trễ thật theo khoảng thời gian còn lại tới điểm kế (phần C, k < 0):", "",
              "| Còn lại (phút) | Mẫu trễ thật | Recall | Bỏ sót |", "|---|---|---|---|"]
    late = cf_df[cf_df.true_late]
    for b in ("0-5", "5-15", "≥15"):
        d = late[late.bucket == b]
        if len(d):
            rc = d.risk.isin({"late", "at_risk"}).mean()
            lines.append(f"| {b} | {len(d)} | {rc:.2f} | {1 - rc:.2f} |")
    lines += ["", "Theo kịch bản (phần C, gộp mọi k):", "", "| Kịch bản | Precision | Recall | F1 |", "|---|---|---|---|"]
    for sc, d in cf_df.groupby("scenario"):
        pred = d.risk.isin({"late", "at_risk"})
        tp, fp, fn = int((pred & d.true_late).sum()), int((pred & ~d.true_late).sum()), int((~pred & d.true_late).sum())
        p, r, f1 = prf(tp, fp, fn)
        lines.append(f"| {sc} | {fmt(p)} | {fmt(r)} | {fmt(f1)} |")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "danh_gia_canh_bao_tre.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    pd.DataFrame(csv_rows).to_csv(out / "danh_gia_canh_bao_tre.csv", index=False)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
