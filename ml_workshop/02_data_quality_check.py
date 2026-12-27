from pathlib import Path
import pandas as pd

def run_quality_check(df):
    print("\n===== 1. KICH THUOC VA NGUON DU LIEU =====")
    print("So dong:", len(df))
    print("So cot:", len(df.columns))
    print("So tuyen:", df["route_id"].nunique())
    print(df["label_type"].value_counts(dropna=False).to_string())

    print("\n===== 2. KIEM TRA TRUNG LAP =====")
    print("Dong trung hoan toan:", df.duplicated().sum())
    print("Trip ID trung (so dong du):", df.duplicated("trip_id").sum())

    # Trung tuyen, thoi diem va loai nhan: danh dau de doi soat.
    times = pd.to_datetime(df["departure_time_full"], errors="coerce", format="mixed")
    keys = pd.DataFrame({
        "route_id": df["route_id"], "time": times,
        "label_type": df["label_type"]
    })
    print("Trung tuyen + thoi diem + loai nhan:", keys.duplicated().sum())

    print("\n===== 3. KIEM TRA GIA TRI THIEU =====")
    missing = pd.DataFrame({
        "so_thieu": df.isna().sum(),
        "ty_le_pct": (df.isna().mean() * 100).round(2)
    }).sort_values("so_thieu", ascending=False)
    print(missing.loc[missing["so_thieu"] > 0].to_string())

    print("\n===== 4. KIEM TRA CAC COT BAT BUOC =====")
    required = [
        "trip_id", "route_id", "departure_time_full", "label_type",
        "actual_travel_time", "osrm_distance_km", "osrm_time_min"
    ]
    print(df[required].isna().sum().to_string())
    print("Thoi diem khong doc duoc (ke ca thieu):", times.isna().sum())

    print("\n===== 5. KIEM TRA GIA TRI SO BAT THUONG =====")
    numeric = [
        "actual_travel_time", "osrm_time_min",
        "osrm_distance_km", "distance_km"
    ]
    for col in numeric:
        values = pd.to_numeric(df[col], errors="coerce")
        print(f"{col}: khong hop le/thieu = {values.isna().sum()}, "
              f"<= 0 = {values.le(0).sum()}, "
              f"min = {values.min():.2f}, max = {values.max():.2f}")
    hours = pd.to_numeric(df["hour"], errors="coerce")
    print("Hour ngoai 0-23 hoac thieu:",
          (~hours.between(0, 23)).sum())

    print("\n===== 6. GIA TRI THIEU THEO LOAI NHAN =====")
    source_cols = ["map_time_min", "temp_c", "travel_mode",
                   "traffic_delay_min", "osrm_origin_snap_m"]
    # Phan tram thieu tinh rieng cho moi loai nhan.
    print(df.groupby("label_type", dropna=False)[source_cols]
            .agg(lambda x: round(x.isna().mean() * 100, 2)).to_string())

    
    print("\n===== 7. CAC CO CAN DOI SOAT =====")
    flags = df["qc_flags"].dropna().astype(str).str.split(";").explode().str.strip()
    flags = flags[flags.ne("")]
    print(flags.value_counts().to_string())
    print("\nTrang thai khop tuyen OSRM:")
    print(df["osrm_route_match_status"].value_counts(dropna=False).to_string())
    print("\nKET THUC: Chi kiem tra, KHONG sua/xoa/gop du lieu.")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    file = root / "data" / "trips_history_13_routes.csv"
    df = pd.read_csv(file, low_memory=False)
    run_quality_check(df)
