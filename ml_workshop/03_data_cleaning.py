from pathlib import Path
import pandas as pd
import numpy as np


def clean_data(df):
    # 1. Lam viec tren ban sao, khong ghi de du lieu dau vao.
    clean = df.copy()
    before_rows, before_cols = clean.shape

    # 2. Kiem tra truoc khi lam sach: dung neu cot bat buoc co loi.
    required = ["trip_id", "route_id", "departure_time_full", "label_type",
                "actual_travel_time", "osrm_distance_km", "osrm_time_min"]
    if clean[required].isna().any().any():
        raise ValueError("Cot bat buoc bi thieu. Can doi soat truoc khi lam sach.")
    if clean.duplicated("trip_id").any():
        raise ValueError("Trip ID trung: can doi soat, khong tu dong xoa.")

    # 3. Chuan hoa chuoi va chuyen cac cot so da xac dinh.
    for col in ["trip_id", "route_id", "label_type", "data_source"]:
        clean[col] = clean[col].astype("string").str.strip()
        if clean[col].isna().any() or clean[col].eq("").any():
            raise ValueError(f"{col} bi thieu hoac rong")
    if clean.duplicated("trip_id").any():
        raise ValueError("Trip ID trung sau khi chuan hoa chuoi")
    numeric = ["actual_travel_time", "osrm_time_min", "osrm_distance_km",
               "distance_km", "est_time_min", "map_time_low_min",
               "map_time_high_min", "map_time_mid_min"]
    for col in numeric:
        converted = pd.to_numeric(clean[col], errors="coerce")
        invalid = clean[col].notna() & (converted.isna() | ~np.isfinite(converted))
        if invalid.any():
            raise ValueError(f"{col}: {int(invalid.sum())} gia tri so can doi soat")
        clean[col] = converted
    for col in ["actual_travel_time", "osrm_time_min",
                "osrm_distance_km", "distance_km"]:
        if clean[col].isna().any() or clean[col].le(0).any():
            raise ValueError(f"{col} co gia tri thieu hoac khong duong")

    # 4. Chuan hoa ngay/gio theo departure_time_full.
    times = pd.to_datetime(clean["departure_time_full"], format="mixed", errors="coerce")
    if times.isna().any():
        raise ValueError("Co thoi diem khong doc duoc; can doi soat.")
    day = times.dt.day_of_week
    expected = {
        "date": times.dt.strftime("%Y-%m-%d"),
        "departure_time": times.dt.strftime("%H:%M"),
        "hour": times.dt.hour,
        "day_of_week": day,
        "is_weekend": day.ge(5).astype(int)
    }
    corrections = {}
    for col, values in expected.items():
        old = clean[col]
        mismatch = old.isna() | old.ne(values).fillna(True)
        corrections[col] = int(mismatch.sum())
        clean[col] = values
    clean["departure_time_full"] = times
    # Giữ nguyên time_slot va is_peak: chưa xac minh quy tac cua project.

    # 5. Loai cot thoi tiet khong co thong tin, chi tren ban sach.
    weather = ["temp_c", "humidity_pct", "rain_mm_h", "is_raining", "weather_desc"]
    dropped = [col for col in weather if clean[col].isna().all()]
    code = clean["weather_code"].astype("string").str.strip().str.lower()
    if (code.isna() | code.isin(["unknown", ""])).all():
        dropped.append("weather_code")
    clean = clean.drop(columns=dropped)
    # Khong dien 0 cho gia tri thieu theo nguon; giu cac cot ghi chu/QC.

    # 6. Tach cac ban ghi CAN DOI SOAT, khong xoa khoi ban sach.
    no_alert = {"no_numeric_flag", "no_manual_range_check"}
    def actionable(value):
        if pd.isna(value):
            return True
        flags = {x.strip() for x in str(value).split(";") if x.strip()}
        return not flags or bool(flags - no_alert)

    alert = clean["qc_flags"].map(actionable)
    endpoint_only = clean["osrm_route_match_status"].eq("endpoint_only_via_unverified")
    review_mask = alert | endpoint_only
    audit_cols = ["trip_id", "route_id", "label_type", "distance_km",
                  "osrm_distance_km", "osrm_time_min", "actual_travel_time",
                  "osrm_route_match_status", "qc_flags", "route_note"]
    review = clean.loc[review_mask, audit_cols].copy()
    review["has_qc_alert"] = alert.loc[review_mask].to_numpy()
    review["endpoint_only_unverified"] = endpoint_only.loc[review_mask].to_numpy()

    # 7. Doi soat ket qua truoc khi xuat.
    assert len(clean) == before_rows
    assert clean["trip_id"].is_unique
    assert clean["route_id"].nunique() == df["route_id"].nunique()
    assert clean["actual_travel_time"].eq(pd.to_numeric(df["actual_travel_time"])).all()

    summary = {
        "rows_before": before_rows, "rows_after": len(clean),
        "rows_removed": before_rows - len(clean),
        "columns_before": before_cols, "columns_after": len(clean.columns),
        "columns_removed": len(dropped),
        "removed_column_names": ";".join(dropped),
        "routes_after": clean["route_id"].nunique(),
        "qc_alert_rows": int(alert.sum()),
        "endpoint_only_rows": int(endpoint_only.sum()),
        "unique_review_rows": int(review_mask.sum()),
        **{f"{col}_corrected": n for col, n in corrections.items()}
    }
    return clean, review, summary


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    source = root / "data" / "trips_history_13_routes.csv"
    out = root / "ml_workshop" / "output"
    df = pd.read_csv(source, low_memory=False)
    clean, review, summary = clean_data(df)
    print("===== 03. DATA CLEANING =====")
    for key, value in summary.items():
        print(f"{key}: {value}")
    print("\nSo mau can doi soat theo tuyen:")
    counts = review.groupby("route_id").size()
    route_order = sorted(clean["route_id"].unique(), key=lambda x: int(x[1:]))
    print(counts.reindex(route_order, fill_value=0).to_string())
    out.mkdir(parents=True, exist_ok=True)
    clean.to_csv(out / "03_trips_cleaned.csv", index=False, encoding="utf-8-sig")
    review.to_csv(out / "03_qc_review.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame([summary]).to_csv(out / "03_cleaning_summary.csv",
                                  index=False, encoding="utf-8-sig")
    print("\nDa xuat:")
    for name in ["03_trips_cleaned.csv", "03_qc_review.csv", "03_cleaning_summary.csv"]:
        print(out / name)
    print("\nGiu nguyen file du lieu dau vao; chua xoa dong can doi soat.")
