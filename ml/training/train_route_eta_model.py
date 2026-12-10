"""
Huấn luyện model ETA dùng được cho MỌI tuyến OSRM (model cho POST /routes/compare).

Vì sao cần model mới?
  Model cũ (train_pipeline.py) học theo route_id R1/R2/R3. Tuyến OSRM trả về trên
  website có id R01, R02... nên model cũ coi như "không biết tuyến", và mọi tuyến
  có quãng đường > 7.5 km đều ra cùng một ETA.

Model mới:
  - Học HỆ SỐ KẸT XE = thời gian thực tế / thời gian tham chiếu (thời gian OSRM),
    theo giờ, thứ, cuối tuần, cao điểm, quãng đường và tốc độ tham chiếu của tuyến
    (quãng đường / thời gian OSRM). Không dùng route_id.
  - ETA dự báo = thời gian OSRM của từng tuyến x hệ số kẹt xe.
  -> Áp dụng được cho tuyến mới; các tuyến khác nhau ra ETA khác nhau.

Thời gian tham chiếu của mỗi chuyến trong dữ liệu huấn luyện, theo thứ tự ưu tiên:
  1. Cột osrm_time_min nếu đã có.
  2. Gọi OSRM cho từng cặp điểm đi-đến (mỗi tuyến chỉ 1 request, lưu cache tại
     data/raw/osrm_reference.csv). Đây là cách đúng nhất vì website cũng dùng OSRM.
  3. Không gọi được OSRM (mất mạng / --no-osrm):
       - dữ liệu TomTom: thời gian không kẹt xe (no_traffic_time_min);
       - dữ liệu khác: phân vị 5% thời gian đi của chính tuyến đó (gần với lúc đường vắng).
     Cách 3 chỉ là xấp xỉ; nên chạy lại trên máy có mạng để dùng cách 2.

Đánh giá (in ra màn hình và lưu ml/models/route_eta_model.metrics.json):
  - Chia train/test theo thời gian trong từng nguồn; dữ liệu TomTom (map_api_forecast)
    chỉ dùng để train.
  - So sánh Baseline (trung bình theo tuyến), RF cũ (theo route_id) và RF mới.
  - Kiểm tra "tuyến chưa từng thấy": lần lượt bỏ 1 tuyến khỏi tập train rồi dự báo
    tuyến đó (leave-one-route-out).
  - MAE theo khung giờ (sáng sớm, cao điểm sáng, trưa, cao điểm chiều, tối, đêm).
  Sau khi đánh giá, model được huấn luyện lại trên toàn bộ dữ liệu rồi mới lưu.

Quãng đường dùng làm đặc trưng: mặc định là cột distance_km của dữ liệu. Với
--use-osrm-distance thì dùng quãng đường OSRM của cặp điểm (giống website). Lưu ý:
distance_km của trips_history là ước lượng thủ công (cao hơn OSRM ~1,3-1,7 lần) và
nhãn của trips_history cao hơn TomTom 1,3-2,8 lần trên cùng cặp điểm; khi quãng
đường giống nhau, model không còn phân biệt được hai nguồn nên MAE tăng. Xem
docs/data-notes.md trước khi đổi.

Cách dùng (từ thư mục gốc repo):
  python ml/training/train_route_eta_model.py
  python ml/training/train_route_eta_model.py --data data/trips_history.csv data/tomtom_trips.csv
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.eta_features import FEATURES, build_feature_frame  # noqa: E402

DEFAULT_DATA = [
    REPO_ROOT / "data" / "trips_history.csv",
    REPO_ROOT / "data" / "tomtom_trips.csv",      # có thì dùng (collect_tomtom.py)
    REPO_ROOT / "data" / "tomtom_live.csv",       # có thì dùng (collect_tomtom.py --live)
    REPO_ROOT / "data" / "measured_trips.csv",    # có thì dùng (dữ liệu đo thật)
]
DEFAULT_OUT = REPO_ROOT / "ml" / "models" / "route_eta_model.joblib"
OSRM_CACHE = REPO_ROOT / "data" / "raw" / "osrm_reference.csv"

TRAIN_ONLY_SOURCES = {"map_api_forecast"}
TOLERANCE_MIN = 10  # mục tiêu đề tài: sai số <= 10 phút


# ---------------------------------------------------------------------------
# Đọc dữ liệu
# ---------------------------------------------------------------------------
def load_trips(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, encoding="utf-8-sig")
    if "departure_time_full" in df.columns:
        departure = pd.to_datetime(df["departure_time_full"], errors="coerce")
    else:
        departure = pd.to_datetime(df["date"].astype(str) + " " + df["departure_time"].astype(str),
                                   errors="coerce")
    out = pd.DataFrame({
        "route_id": df["route_id"].astype(str),
        "departure": departure,
        "distance_km": pd.to_numeric(df["distance_km"], errors="coerce"),
        "actual_travel_time": pd.to_numeric(df["actual_travel_time"], errors="coerce"),
        "source": (df["label_type"].astype(str) if "label_type" in df.columns else path.stem),
    })
    for col in ("origin_lat", "origin_lon", "dest_lat", "dest_lon",
                "osrm_time_min", "no_traffic_time_min"):
        out[col] = pd.to_numeric(df[col], errors="coerce") if col in df.columns else np.nan
    before = len(out)
    out = out.dropna(subset=["departure", "distance_km", "actual_travel_time"])
    out = out[(out["actual_travel_time"] > 0) & (out["distance_km"] > 0)]
    if len(out) < before:
        print(f"   ({path.name}: bỏ {before - len(out)} dòng thiếu/không hợp lệ)")
    return out


# ---------------------------------------------------------------------------
# Thời gian tham chiếu
# ---------------------------------------------------------------------------
def fetch_osrm_reference(df: pd.DataFrame, use_network: bool) -> pd.DataFrame:
    """Thời gian OSRM cho mỗi cặp (route_id, điểm đi, điểm đến); có cache trên đĩa."""
    keys = ["route_id", "origin_lat", "origin_lon", "dest_lat", "dest_lon"]
    pairs = (df.dropna(subset=keys[1:]).groupby(keys, as_index=False)["distance_km"].median()
             .rename(columns={"distance_km": "median_distance_km"}))
    cache = (pd.read_csv(OSRM_CACHE) if OSRM_CACHE.exists()
             else pd.DataFrame(columns=keys + ["osrm_ref_min", "osrm_distance_km"]))
    if "osrm_distance_km" not in cache.columns:  # cache cũ chưa lưu quãng đường
        cache["osrm_distance_km"] = np.nan
    out_cols = keys + ["osrm_ref_min", "osrm_distance_km"]
    merged = pairs.merge(cache[out_cols], on=keys, how="left")
    missing = merged[merged["osrm_ref_min"].isna()]

    if use_network and not missing.empty:
        try:
            from osm.routing.route_service import get_route_from_osrm
        except Exception as exc:  # thiếu requests...
            print(f"   ! Không dùng được OSRM ({exc}); dùng thời gian tham chiếu xấp xỉ.")
            get_route_from_osrm = None
        new_rows = []
        for row in missing.itertuples(index=False):
            if get_route_from_osrm is None:
                break
            try:
                options = get_route_from_osrm(row.origin_lon, row.origin_lat, row.dest_lon, row.dest_lat)
            except Exception as exc:
                print(f"   ! OSRM lỗi cho tuyến {row.route_id}: {exc}")
                print("     -> dùng thời gian tham chiếu xấp xỉ cho các tuyến còn thiếu.")
                break
            # Lấy tuyến chính của OSRM (nhanh nhất), giống tuyến R01 mà website gửi cho model.
            # (Không chọn theo quãng đường ghi trong dữ liệu vì cột đó là ước lượng thủ công.)
            best = options[0]
            new_rows.append({**{k: getattr(row, k) for k in keys}, "osrm_ref_min": best["osrm_duration_min"],
                             "osrm_distance_km": best["distance_km"]})
            print(f"   OSRM {row.route_id}: {best['osrm_duration_min']} phút, {best['distance_km']} km "
                  f"(thực tế ~{row.median_distance_km:.2f} km)")
        if new_rows:
            new_df = pd.DataFrame(new_rows)
            # Không nối với bảng rỗng (pandas cảnh báo FutureWarning)
            cache = new_df if cache.empty else pd.concat([cache, new_df], ignore_index=True)
            OSRM_CACHE.parent.mkdir(parents=True, exist_ok=True)
            cache.drop_duplicates(keys, keep="last").to_csv(OSRM_CACHE, index=False)
            merged = pairs.merge(cache[out_cols], on=keys, how="left")
    return merged[out_cols]


def attach_reference(df: pd.DataFrame, use_network: bool, use_osrm_distance: bool = False) -> pd.DataFrame:
    df = df.copy()
    df["ref_time_min"] = np.nan
    df["ref_source"] = ""
    df["distance_reported_km"] = df["distance_km"]
    df["distance_source"] = "reported"

    has_osrm = df["osrm_time_min"] > 0
    df.loc[has_osrm, "ref_time_min"] = df.loc[has_osrm, "osrm_time_min"]
    df.loc[has_osrm, "ref_source"] = "osrm"

    keys = ["route_id", "origin_lat", "origin_lon", "dest_lat", "dest_lon"]
    ref = fetch_osrm_reference(df[~has_osrm], use_network)
    if not ref.empty:
        df = df.merge(ref, on=keys, how="left")
        df["osrm_ref_min"] = pd.to_numeric(df["osrm_ref_min"], errors="coerce")
        df["osrm_distance_km"] = pd.to_numeric(df["osrm_distance_km"], errors="coerce")
        fill = df["ref_time_min"].isna() & (df["osrm_ref_min"] > 0)
        df.loc[fill, "ref_time_min"] = df.loc[fill, "osrm_ref_min"]
        df.loc[fill, "ref_source"] = "osrm"
        if use_osrm_distance:
            use = fill & (df["osrm_distance_km"] > 0)
            df.loc[use, "distance_km"] = df.loc[use, "osrm_distance_km"]
            df.loc[use, "distance_source"] = "osrm"
        df = df.drop(columns=["osrm_ref_min", "osrm_distance_km"])

    # Xấp xỉ khi không có OSRM
    fill = df["ref_time_min"].isna() & (df["no_traffic_time_min"] > 0)
    df.loc[fill, "ref_time_min"] = df.loc[fill, "no_traffic_time_min"]
    df.loc[fill, "ref_source"] = "tomtom_free_flow"

    fill = df["ref_time_min"].isna()
    if fill.any():
        # Theo tuyến (gộp mọi nguồn) để vài chuyến đo thật không tự làm mốc cho chính nó
        p05 = df.groupby("route_id")["actual_travel_time"].transform(lambda s: s.quantile(0.05))
        df.loc[fill, "ref_time_min"] = p05[fill]
        df.loc[fill, "ref_source"] = "route_p05_approx"
    return df


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------
def new_model() -> RandomForestRegressor:
    return RandomForestRegressor(n_estimators=300, min_samples_leaf=3, random_state=42, n_jobs=-1)


def fit_ratio_model(train: pd.DataFrame) -> RandomForestRegressor:
    X = build_feature_frame(train["departure"], train["distance_km"], train["ref_time_min"])
    y = train["actual_travel_time"] / train["ref_time_min"]
    return new_model().fit(X[FEATURES], y)


def predict_ratio_model(model, df: pd.DataFrame) -> np.ndarray:
    X = build_feature_frame(df["departure"], df["distance_km"], df["ref_time_min"])
    return model.predict(X[FEATURES]) * df["ref_time_min"].to_numpy()


OLD_FEATURES = ["route_id", "distance_km", "hour_of_day", "day_of_week", "is_weekend", "is_rush_hour"]


def _old_frame(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "route_id": df["route_id"].to_numpy(),
        "distance_km": df["distance_km"].to_numpy(),
        "hour_of_day": df["departure"].dt.hour.to_numpy(),
        "day_of_week": df["departure"].dt.dayofweek.to_numpy(),
        "is_weekend": (df["departure"].dt.dayofweek >= 5).astype(int).to_numpy(),
        "is_rush_hour": df["departure"].dt.hour.isin([7, 8, 17, 18]).astype(int).to_numpy(),
    })


def fit_old_model(train: pd.DataFrame) -> Pipeline:
    """Tái tạo model cũ của train_pipeline.py (theo route_id) để so sánh công bằng."""
    pipe = Pipeline([
        ("pre", ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore"), ["route_id"])],
                                  remainder="passthrough")),
        ("rf", RandomForestRegressor(n_estimators=100, max_depth=12, random_state=42)),
    ])
    return pipe.fit(_old_frame(train), train["actual_travel_time"])


TIME_SLOTS = [  # (mã, tên hiển thị, giờ bắt đầu..kết thúc), cùng cách chia với trips_history
    ("sang_som", "Sáng sớm (6h)", range(6, 7)),
    ("cao_diem_sang", "Cao điểm sáng (7-9h)", range(7, 10)),
    ("trua", "Trưa (10-14h)", range(10, 15)),
    ("cao_diem_chieu", "Cao điểm chiều (15-19h)", range(15, 20)),
    ("toi", "Tối (20-23h)", range(20, 24)),
    ("dem", "Đêm (0-5h)", range(0, 6)),
]


def time_slot_of(hour: int) -> str:
    return next(code for code, _, hours in TIME_SLOTS if hour in hours)


def metrics(y_true, y_pred) -> dict:
    err = np.abs(np.asarray(y_true) - np.asarray(y_pred))
    return {"mae_min": round(float(err.mean()), 2),
            "within_10min_pct": round(float((err <= TOLERANCE_MIN).mean() * 100), 1),
            "n": int(len(err))}


def evaluate(train: pd.DataFrame, test: pd.DataFrame) -> dict:
    route_mean = train.groupby("route_id")["actual_travel_time"].mean()
    baseline = test["route_id"].map(route_mean).fillna(train["actual_travel_time"].mean())
    old = fit_old_model(train).predict(_old_frame(test))
    new = predict_ratio_model(fit_ratio_model(train), test)
    y = test["actual_travel_time"]
    return {"baseline_route_mean": metrics(y, baseline),
            "rf_old_route_id": metrics(y, old),
            "rf_new_ratio": metrics(y, new),
            "_preds": (baseline.to_numpy(), old, new)}


def split_by_time(df: pd.DataFrame, ratio: float = 0.8):
    train_parts, test_parts = [], []
    for source, group in df.groupby("source", sort=False):
        group = group.sort_values("departure")
        if source in TRAIN_ONLY_SOURCES:
            train_parts.append(group)
            continue
        cut = int(len(group) * ratio)
        train_parts.append(group.iloc[:cut])
        test_parts.append(group.iloc[cut:])
    return pd.concat(train_parts), pd.concat(test_parts)


# ---------------------------------------------------------------------------
def print_table(title: str, rows: list[tuple[str, dict]]) -> None:
    print(f"\n{title}")
    print(f"  {'':<26} | {'Baseline':>9} | {'RF cũ':>9} | {'RF mới':>9} | Số dòng")
    print("  " + "-" * 70)
    for name, res in rows:
        print(f"  {name:<26} | {res['baseline_route_mean']['mae_min']:>9.2f} | "
              f"{res['rf_old_route_id']['mae_min']:>9.2f} | {res['rf_new_ratio']['mae_min']:>9.2f} | "
              f"{res['rf_new_ratio']['n']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--data", nargs="+", type=Path, help="Các file CSV (mặc định: các file có sẵn trong data/)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--no-osrm", action="store_true", help="Không gọi OSRM, dùng thời gian tham chiếu xấp xỉ")
    parser.add_argument("--use-osrm-distance", action="store_true",
                        help="Dùng quãng đường OSRM của cặp điểm thay cho distance_km trong dữ liệu")
    args = parser.parse_args()

    files = args.data or [p for p in DEFAULT_DATA if p.exists()]
    frames = []
    for path in files:
        if not path.exists():
            sys.exit(f"[LỖI] Không tìm thấy {path}")
        frames.append(load_trips(path))
    df = pd.concat(frames, ignore_index=True)

    print("=" * 74)
    print(f" DỮ LIỆU: {len(df)} chuyến từ {len(files)} file")
    for source, n in df["source"].value_counts().items():
        note = " (chỉ dùng để train)" if source in TRAIN_ONLY_SOURCES else ""
        print(f"   - {source}: {n}{note}")

    df = attach_reference(df, use_network=not args.no_osrm, use_osrm_distance=args.use_osrm_distance)
    ref_counts = df["ref_source"].value_counts().to_dict()
    distance_counts = df["distance_source"].value_counts().to_dict()
    print(f" Thời gian tham chiếu: {ref_counts}")
    print(f" Quãng đường dùng làm đặc trưng: {distance_counts}")
    if "route_p05_approx" in ref_counts or "tomtom_free_flow" in ref_counts:
        print("   ! Có dòng dùng thời gian tham chiếu XẤP XỈ (không phải OSRM). Chạy lại trên máy có mạng\n"
              "     để lấy thời gian OSRM, khi đó ETA trên website sẽ khớp thang đo tốt hơn.")
    print("=" * 74)

    # 1. Đánh giá theo thời gian
    train, test = split_by_time(df)
    overall = evaluate(train, test)
    rows = [("Toàn bộ tập test", overall)]
    base_pred, old_pred, new_pred = overall.pop("_preds")
    test = test.assign(_b=base_pred, _o=old_pred, _n=new_pred)
    by_source = {}
    for source, g in test.groupby("source"):
        by_source[source] = {"baseline_route_mean": metrics(g["actual_travel_time"], g["_b"]),
                             "rf_old_route_id": metrics(g["actual_travel_time"], g["_o"]),
                             "rf_new_ratio": metrics(g["actual_travel_time"], g["_n"])}
        if test["source"].nunique() > 1:
            rows.append((f"  nguồn {source}", by_source[source]))
    print_table("1) MAE (phút) trên tập test, chia theo thời gian:", rows)
    for name in ("baseline_route_mean", "rf_old_route_id", "rf_new_ratio"):
        print(f"     Tỷ lệ sai số <= {TOLERANCE_MIN} phút - {name}: {overall[name]['within_10min_pct']}%")

    # 1b. Theo khung giờ: model sai nhiều nhất lúc nào?
    test["_slot"] = test["departure"].dt.hour.map(time_slot_of)
    by_time_slot = {}
    for code, label, _ in TIME_SLOTS:
        g = test[test["_slot"] == code]
        if g.empty:
            continue
        by_time_slot[code] = {"label": label,
                              "baseline_route_mean": metrics(g["actual_travel_time"], g["_b"]),
                              "rf_old_route_id": metrics(g["actual_travel_time"], g["_o"]),
                              "rf_new_ratio": metrics(g["actual_travel_time"], g["_n"])}
    print_table("1b) MAE (phút) theo khung giờ, tập test:",
                [(v["label"], v) for v in by_time_slot.values()])

    # 2. Tuyến chưa từng thấy (leave-one-route-out)
    loro = {}
    evaluable = df[~df["source"].isin(TRAIN_ONLY_SOURCES)]
    for route in sorted(evaluable["route_id"].unique()):
        tr = df[df["route_id"] != route]
        te = evaluable[evaluable["route_id"] == route]
        if tr.empty or te.empty:
            continue
        res = evaluate(tr, te)
        res.pop("_preds")
        loro[route] = res
    if loro:
        print_table("2) Tuyến chưa từng thấy - bỏ 1 tuyến khỏi train rồi dự báo tuyến đó (MAE, phút):",
                    [(f"Tuyến {r}", res) for r, res in loro.items()])

    # 3. Ví dụ: cùng một tuyến, ETA thay đổi theo giờ khởi hành
    final_model = fit_ratio_model(df)
    sample = df.groupby("route_id").first().reset_index()
    print("\n3) ETA model mới (phút) theo giờ khởi hành, thứ Hai:")
    hours = [6, 8, 12, 17, 22]
    print("  " + f"{'Tuyến':<8}" + "".join(f"{h:>7}h" for h in hours))
    for r in sample.itertuples(index=False):
        probe = pd.DataFrame({
            "departure": [pd.Timestamp(2026, 11, 30, h) for h in hours],
            "distance_km": [r.distance_km] * len(hours),
            "ref_time_min": [r.ref_time_min] * len(hours),
        })
        print("  " + f"{r.route_id:<8}" + "".join(f"{v:>8.1f}" for v in predict_ratio_model(final_model, probe)))

    # 4. Lưu model huấn luyện trên toàn bộ dữ liệu
    report = {
        "version": "route_eta_ratio_v1",
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_files": [str(p.relative_to(REPO_ROOT)) if p.is_relative_to(REPO_ROOT) else str(p) for p in files],
        "rows": int(len(df)),
        "rows_by_source": df["source"].value_counts().to_dict(),
        "reference": ref_counts,
        "features": FEATURES,
        # Khoảng hệ số kẹt xe gặp trong dữ liệu (nới 20%); backend kẹp dự báo trong khoảng này
        "ratio_range": [
            round(float((df["actual_travel_time"] / df["ref_time_min"]).min()) * 0.8, 3),
            round(float((df["actual_travel_time"] / df["ref_time_min"]).max()) * 1.2, 3),
        ],
        "target": "actual_travel_time / ref_time_min (ETA = thời gian OSRM x hệ số)",
        "distance_source": distance_counts,
        "metrics": {"time_split": {"overall": overall, "by_source": by_source, "by_time_slot": by_time_slot},
                    "leave_one_route_out": loro},
        "note": ("Dữ liệu map_estimate / map_api_forecast là ước tính của bản đồ, "
                 "không phải thời gian đo thật; chỉ MAE trên nguồn 'measured' phản ánh độ chính xác thực tế."),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({**report, "model": final_model}, args.out)
    args.out.with_suffix(".metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                                     encoding="utf-8")
    print(f"\n[OK] Đã lưu model: {args.out}")
    print(f"[OK] Đã lưu báo cáo: {args.out.with_suffix('.metrics.json')}")


if __name__ == "__main__":
    main()
