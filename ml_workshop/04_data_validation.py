from pathlib import Path
import numpy as np
import pandas as pd


def validate_data(df, original, prior_review):
    # Kiểm định chỉ đọc; phân biệt lỗi cấu trúc (FAIL) và cảnh báo (WARN).
    checks = []
    def check(name, count, severity, detail):
        count = int(count)
        checks.append({"check": name, "status": severity if count else "PASS",
                       "issue_count": count, "detail": detail})

    required = ["trip_id", "route_id", "route_name", "date", "departure_time",
                "departure_time_full", "hour", "day_of_week", "is_weekend",
                "is_peak", "time_slot", "data_source", "label_type",
                "actual_travel_time", "est_time_min", "distance_km",
                "osrm_distance_km", "osrm_time_min", "origin_lat", "origin_lon",
                "dest_lat", "dest_lon", "qc_flags", "osrm_route_match_status"]
    missing_columns = sorted(set(required) - set(df.columns))
    if missing_columns:
        raise ValueError(f"Thieu cot bat buoc: {missing_columns}")
    missing_required = df[required].isna().any(axis=1)
    check("required_values_missing", missing_required.sum(), "FAIL",
          "So dong thieu it nhat mot cot bat buoc.")
    expected_routes = {f"R{i}" for i in range(1,14)}
    check("expected_routes", len(set(df["route_id"].dropna()) ^ expected_routes), "FAIL",
          "So ma tuyen thieu hoac thua so voi R1-R13.")
    check("row_count_changed", abs(len(df)-len(original)), "FAIL",
          "So dong chenhlech so voi du lieu goc.")
    check("trip_id_duplicate", df.duplicated("trip_id").sum(), "FAIL",
          "So dong co trip_id trung.")
    check("entire_row_duplicate", df.duplicated().sum(), "FAIL",
          "So dong trung hoan toan.")

    # Kiem tra bao toan ID, nhan, nguon va cac gia tri tham chieu.
    ids_match = set(df["trip_id"].dropna()) == set(original["trip_id"].dropna())
    check("trip_ids_changed", len(set(df["trip_id"].dropna()) ^ set(original["trip_id"].dropna())),
          "FAIL", "So ID thieu hoac them so voi du lieu goc.")
    preserve = ["actual_travel_time", "est_time_min", "distance_km", "osrm_distance_km",
                "osrm_time_min", "origin_lat", "origin_lon", "dest_lat", "dest_lon",
                "label_type", "data_source", "route_id", "qc_flags", "osrm_route_match_status"]
    if ids_match and df["trip_id"].is_unique and original["trip_id"].is_unique:
        a = original.set_index("trip_id")
        b = df.set_index("trip_id").reindex(a.index)
        changed = pd.Series(False, index=a.index)
        for col in preserve:
            if pd.api.types.is_numeric_dtype(a[col]):
                x = pd.to_numeric(a[col], errors="coerce")
                y = pd.to_numeric(b[col], errors="coerce")
                same = pd.Series(np.isclose(x, y, rtol=1e-10, atol=1e-10, equal_nan=True), index=a.index)
            else:
                same = a[col].eq(b[col]).fillna(False) | (a[col].isna() & b[col].isna())
            changed |= ~same
        at = pd.to_datetime(a["departure_time_full"], errors="coerce", format="mixed")
        bt = pd.to_datetime(b["departure_time_full"], errors="coerce", format="mixed")
        changed |= ~at.eq(bt)
        check("original_values_changed", changed.sum(), "FAIL",
              "So dong thay doi nhan, tham chieu, nguon, toa do, co QC hoac thoi diem.")
    else:
        check("original_values_comparison_unavailable", 1, "FAIL", "Khong the can chinh trip_id de doi chieu.")

    # Cac cot so, mien gia tri va thoi gian.
    nums = df[["actual_travel_time","est_time_min","distance_km","osrm_distance_km","osrm_time_min"]].apply(pd.to_numeric, errors="coerce")
    bad_number = (~np.isfinite(nums) | nums.le(0)).any(axis=1)
    check("invalid_positive_numbers", bad_number.sum(), "FAIL", "So dong co thoi gian/khoang cach khong duong, thieu hoac vo han.")
    times = pd.to_datetime(df["departure_time_full"], errors="coerce", format="mixed")
    check("unparseable_departure_time", times.isna().sum(), "FAIL", "So dong khong doc duoc ngay gio.")
    keys = pd.DataFrame({"route":df["route_id"], "time":times, "label":df["label_type"]})
    check("duplicate_route_time_label", keys.duplicated().sum(), "FAIL", "So dong trung khoa tuyen + thoi diem + loai nhan.")
    temporal_bad = (
        ~df["date"].astype("string").eq(times.dt.strftime("%Y-%m-%d")).fillna(False)
        | ~df["departure_time"].astype("string").eq(times.dt.strftime("%H:%M")).fillna(False)
        | ~pd.to_numeric(df["hour"], errors="coerce").eq(times.dt.hour)
        | ~pd.to_numeric(df["day_of_week"],errors="coerce").eq(times.dt.day_of_week)
        | ~pd.to_numeric(df["is_weekend"],errors="coerce").eq(times.dt.day_of_week.ge(5).astype(int))
        | ~pd.to_numeric(df["is_peak"],errors="coerce").isin([0,1])
    )
    check("time_fields_inconsistent", temporal_bad.sum(), "FAIL", "So dong co ngay/gio/thu/cuoi tuan khong khop, hoac is_peak khong nhi phan.")
    hour_groups = df.groupby("hour")[["time_slot","is_peak"]].nunique(dropna=False)
    check("hour_slot_peak_inconsistent", hour_groups.gt(1).any(axis=1).sum(), "WARN", "So khung gio co nhieu quy uoc time_slot/is_peak; khong xac minh quy uoc goc.")

    # Nguon va loai nhan phai phu hop theo quy uoc cua bo du lieu.
    source_map = {"map_estimate":"manual", "map_api_forecast":"tomtom_api", "map_api_live":"tomtom_live"}
    source_bad = ~df["label_type"].map(source_map).astype("string").eq(df["data_source"].astype("string")).fillna(False)
    check("source_label_mismatch", source_bad.sum(), "FAIL", "So dong co data_source khong phu hop label_type.")

    # Toa do va tinh nhat quan cua tuyen co dinh.
    coords = df[["origin_lat","origin_lon","dest_lat","dest_lon"]].apply(pd.to_numeric, errors="coerce")
    invalid_coord = (~np.isfinite(coords)).any(axis=1) | ~coords["origin_lat"].between(-90,90) | ~coords["dest_lat"].between(-90,90) | ~coords["origin_lon"].between(-180,180) | ~coords["dest_lon"].between(-180,180)
    check("coordinate_out_of_range", invalid_coord.sum(), "FAIL", "So dong co toa do thieu, vo han hoac ngoai mien.")
    fixed_cols = ["origin_lat","origin_lon","dest_lat","dest_lon","osrm_distance_km","osrm_time_min"]
    inconsistent_routes = df.groupby("route_id")[fixed_cols].nunique(dropna=False).gt(1).any(axis=1)
    check("route_reference_inconsistent", inconsistent_routes.sum(), "FAIL", "So tuyen co nhieu toa do hoac tham chieu OSRM.")
    # Haversine: khoang cach duong chim bay; dung sai 0.01 km do lam tron.
    lat1, lat2 = np.radians(coords["origin_lat"]), np.radians(coords["dest_lat"])
    dlat = lat2 - lat1
    dlon = np.radians(coords["dest_lon"] - coords["origin_lon"])
    h = np.sin(dlat/2)**2 + np.cos(lat1)*np.cos(lat2)*np.sin(dlon/2)**2
    straight = (2*6371.0088*np.arcsin(np.sqrt(np.clip(h,0,1)))).where(~invalid_coord)
    raw_short = nums["distance_km"].add(0.01).lt(straight)
    osrm_short = nums["osrm_distance_km"].add(0.01).lt(straight)
    check("raw_distance_below_straight", raw_short.sum(), "WARN", "So dong khoang cach ghi nhan ngan hon duong chim bay (dung sai 10 m).")
    check("osrm_distance_below_straight", osrm_short.sum(), "WARN", "So dong OSRM ngan hon duong chim bay (dung sai 10 m).")

    # Kiem tra doc lap sai lech theo cong thuc lay OSRM lam mau so.
    delta_pct = (nums["distance_km"]-nums["osrm_distance_km"]).abs().div(nums["osrm_distance_km"])*100
    deviation = delta_pct.gt(20)
    flag = df["qc_flags"].fillna("").str.split(";").map(lambda x: "distance_diff_gt_20pct" in {t.strip() for t in x})
    new_deviation = deviation & ~flag
    check("distance_deviation_gt20_osrm_denominator", deviation.sum(), "WARN", "So dong |distance_km - osrm_distance_km| / osrm_distance_km > 20%.")
    check("deviation_not_in_existing_flag", new_deviation.sum(), "WARN", "So dong vuot nguong theo cong thuc nay nhung chua co co cu; quy tac co the khac.")
    endpoint = df["osrm_route_match_status"].eq("endpoint_only_via_unverified")
    check("endpoint_only_osrm", endpoint.sum(), "WARN", "So dong chua xac minh via/hinh hoc tuyen OSRM.")
    lower, upper = pd.to_numeric(df["map_time_low_min"],errors="coerce"), pd.to_numeric(df["map_time_high_min"],errors="coerce")
    manual = df["label_type"].eq("map_estimate")
    range_invalid = manual & (lower.isna()|upper.isna()|lower.le(0)|upper.le(0)|lower.gt(upper))
    outside = manual & ~range_invalid & (nums["actual_travel_time"].lt(lower)|nums["actual_travel_time"].gt(upper))
    check("manual_map_range_missing_or_invalid", range_invalid.sum(), "WARN", "So dong map_estimate khong co khoang hop le.")
    check("label_outside_manual_range", outside.sum(), "WARN", "So dong nhan nam ngoai khoang map_estimate hop le.")

    # Phat hien truc tiep mot nguy co ro rang ve data leakage.
    same_target = nums["est_time_min"].eq(nums["actual_travel_time"])
    check("feature_equals_target", same_target.sum(), "WARN", "est_time_min bang nhan actual_travel_time: khong dung lam feature. Can kiem tra cac cot hau nghiem khac o buoc 06.")

    # Lam moi danh sach doi soat; giu het ban ghi can kiem tra tu buoc 03.
    prior = df["trip_id"].isin(prior_review["trip_id"])
    checked_prior = set(prior_review["trip_id"]) - set(df["trip_id"])
    check("unknown_ids_in_prior_review", len(checked_prior), "FAIL", "So ID doi soat buoc 03 khong ton tai trong ban sach.")
    review = prior | deviation | raw_short | osrm_short | endpoint | range_invalid | outside
    route = pd.DataFrame({
        "route_id": df["route_id"], "samples": 1, "prior_review": prior.astype(int),
        "distance_gt20": deviation.astype(int), "new_distance_alert": new_deviation.astype(int),
        "raw_below_straight": raw_short.astype(int), "osrm_below_straight": osrm_short.astype(int),
        "endpoint_only": endpoint.astype(int), "review_total": review.astype(int)
    }).groupby("route_id", as_index=False).sum(numeric_only=True)
    route = route.sort_values("route_id", key=lambda s: pd.to_numeric(s.astype("string").str.extract(r"(\d+)", expand=False), errors="coerce").fillna(99999))

    details = df.loc[review, ["trip_id","route_id","label_type","distance_km","osrm_distance_km",
                              "actual_travel_time","osrm_time_min","qc_flags","osrm_route_match_status"]].copy()
    details["straight_line_km"] = straight.loc[review].round(4)
    details["distance_delta_pct_vs_osrm"] = delta_pct.loc[review].round(2)
    details["new_distance_alert"] = new_deviation.loc[review]
    details["prior_review"] = prior.loc[review]
    details["raw_below_straight"] = raw_short.loc[review]
    report = pd.DataFrame(checks)
    return report, route, details


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    output = root / "ml_workshop" / "output"
    original = pd.read_csv(root / "data" / "trips_history_13_routes.csv", low_memory=False)
    df = pd.read_csv(output / "03_trips_cleaned.csv", low_memory=False)
    prior_review = pd.read_csv(output / "03_qc_review.csv", low_memory=False)
    report, route, details = validate_data(df, original, prior_review)
    print("===== 04. DATA VALIDATION =====")
    print("So dong:", len(df), "| So cot:", len(df.columns), "| So tuyen:", df["route_id"].nunique())
    print(report[["check","status","issue_count"]].to_string(index=False))
    print("\nTong so kiem tra theo trang thai:")
    print(report["status"].value_counts().to_string())
    print("\nDoi soat theo tuyen:")
    print(route.to_string(index=False))
    print("\nSo ID can doi soat (khong tinh trung):", len(details))
    output.mkdir(parents=True, exist_ok=True)
    files = {"04_validation_report.csv":report, "04_route_validation.csv":route, "04_qc_review.csv":details}
    for filename, table in files.items():
        table.to_csv(output / filename, index=False, encoding="utf-8-sig")
        print("Da xuat:", output / filename)
    print("\nKet luan: " + ("CO LOI CAU TRUC - dung de doi soat." if report.status.eq("FAIL").any()
                               else "DAT kiem dinh cau truc; VAN CAN ra soat canh bao nghiep vu."))
    print("Khong sua/xoa du lieu sach. Chua ket luan du dieu kien huan luyen.")
    if report.status.eq("FAIL").any():
        raise SystemExit(1)
