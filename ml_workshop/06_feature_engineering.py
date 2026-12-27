from pathlib import Path
import json
import numpy as np
import pandas as pd

# Hai bo dac trung duoc dinh nghia truoc khi chia train/test.
BASE_FEATURES = ["route_id", "osrm_distance_km", "osrm_time_min",
                 "hour", "day_of_week", "is_peak", "is_weekend"]
ENGINEERED_FEATURES = ["route_id", "osrm_distance_km", "osrm_time_min",
                       "hour_sin", "hour_cos", "weekday_sin", "weekday_cos",
                       "is_peak", "is_weekend"]
FEATURE_COLUMNS = list(dict.fromkeys(BASE_FEATURES + ENGINEERED_FEATURES))
METADATA = ["trip_id", "departure_time_full", "label_type", "data_source",
            "needs_review", "osrm_route_match_status"]
TARGETS = ["target_eta_min", "target_factor"]


def build_features(clean, review_ids):
    # Dinh nghia input (X) - target (y) - metadata rieng, khong fit gi tren toan bo du lieu.
    required = ["trip_id","route_id","departure_time_full","label_type","data_source",
                "osrm_route_match_status","hour","day_of_week","is_peak","is_weekend",
                "osrm_distance_km","osrm_time_min","actual_travel_time"]
    missing = set(required)-set(clean.columns)
    if missing:
        raise ValueError("Thieu cot: " + ", ".join(sorted(missing)))
    if clean[required].isna().any().any() or not clean.trip_id.is_unique:
        raise ValueError("Cot bat buoc thieu hoac trip_id trung")
    if not set(review_ids).issubset(set(clean.trip_id)):
        raise ValueError("ID doi soat khong khop voi du lieu sach")
    t = pd.to_datetime(clean["departure_time_full"], format="mixed", errors="coerce")
    if t.isna().any():
        raise ValueError("Ngay gio khong hop le")

    # Gio va thu co the biet truoc luc xuat phat.
    hour = t.dt.hour
    weekday = t.dt.day_of_week  # 0 = Thu Hai, 6 = Chu Nhat
    weekend = weekday.ge(5).astype(int)
    # Quy uoc is_peak duoc quan sat trong bo du lieu: 07-09 va 15-19.
    # Khong khang dinh la quy uoc khung gio cao diem chuan chung.
    peak = (hour.between(7,9) | hour.between(15,19)).astype(int)
    for col,values in {"hour":hour,"day_of_week":weekday,
                       "is_weekend":weekend,"is_peak":peak}.items():
        if not pd.to_numeric(clean[col],errors="coerce").eq(values).all():
            raise ValueError(f"{col} khong khop quy uoc, can doi soat")

    f = clean[["trip_id","route_id","label_type","data_source","osrm_route_match_status"]].copy()
    f["departure_time_full"] = t.dt.strftime("%Y-%m-%d %H:%M:%S")
    f["needs_review"] = clean.trip_id.isin(review_ids).astype(int)
    f["hour"] = hour
    f["day_of_week"] = weekday
    f["is_weekend"] = weekend
    f["is_peak"] = peak
    for col in ["osrm_distance_km","osrm_time_min"]:
        f[col] = pd.to_numeric(clean[col],errors="coerce")
    # Cyclical encoding: 23h va 0h nam gan nhau tren vong tron.
    f["hour_sin"] = np.sin(2*np.pi*hour/24)
    f["hour_cos"] = np.cos(2*np.pi*hour/24)
    f["weekday_sin"] = np.sin(2*np.pi*weekday/7)
    f["weekday_cos"] = np.cos(2*np.pi*weekday/7)

    # Nhan proxy (uoc tinh/du bao ban do), KHONG phai thoi gian xe do.
    f["target_eta_min"] = pd.to_numeric(clean["actual_travel_time"],errors="coerce")
    if (not np.isfinite(f[["osrm_distance_km","osrm_time_min","target_eta_min"]]).all().all()
            or f[["osrm_distance_km","osrm_time_min","target_eta_min"]].le(0).any().any()):
        raise ValueError("Co gia tri so bat buoc thieu/vo han/khong duong")
    f["target_factor"] = f["target_eta_min"] / f["osrm_time_min"]
    # target_factor la y thu hai de du bao he so, tuyet doi khong dua vao X.
    columns = METADATA + FEATURE_COLUMNS + TARGETS
    f = f[columns]
    schema = {
        "baseline_features": BASE_FEATURES,
        "engineered_features": ENGINEERED_FEATURES,
        "categorical_features": ["route_id"],
        "metadata_columns": METADATA,
        "target_columns": TARGETS,
        "recommended_factor_target": "target_factor",
        "eta_target": "target_eta_min",
        "eta_reconstruction": "predicted_eta_min = osrm_time_min * predicted_factor",
        "route_encoding": "Fit one-hot on TRAIN only, handle_unknown='ignore'; no ordinal route ID.",
        "time_rules": {"weekday": "Monday=0, Sunday=6", "hours": "integer 0..23",
                       "peak_hours": "07..09 and 15..19, observed dataset convention"},
        "scope": "Fixed known routes R1-R13, map proxy labels; OSRM via remains unverified for R4-R13.",
        "training_rule": "Select X only from one explicit allowlist. Do not include targets, split metadata, QC or source.",
        "split_rule": "No fitting, averaging, scaling, imputation, or encoder learned here; fit in train after step 07.",
        "warning": "All labels are estimated/forecast proxy, not measured delivery time; route/source/date confounding persists."
    }

    # Ghi ly do cho moi cot dau vao va moi cot tao moi.
    reason = {
        "route_id": ("FEATURE_CATEGORICAL","Ma tuyen co dinh, ma hoa sau khi chia train/test."),
        "osrm_distance_km": ("FEATURE","Quang duong tham chieu OSRM, co san truoc chuyen; con can doi soat hinh hoc."),
        "osrm_time_min": ("FEATURE","Thoi gian tham chieu OSRM, co san truoc chuyen."),
        "hour": ("FEATURE_BASELINE","Gio 0-23, dung trong bo co ban."),
        "day_of_week": ("FEATURE_BASELINE","Thu 0-6, dung trong bo co ban."),
        "is_peak": ("FEATURE","Co cao diem theo quy uoc cua du lieu."),
        "is_weekend": ("FEATURE","Co cuoi tuan, tinh tu ngay xuat phat."),
        "trip_id": ("METADATA","Dinh danh, de doi soat va chia tap."),
        "departure_time_full": ("METADATA","Thoi diem de chia tap theo thoi gian, khong dua truc tiep vao X."),
        "label_type": ("METADATA","Nguon nhan de danh gia rieng; khong dung lam X."),
        "data_source": ("METADATA","Nguon thu thap, co nguy co ma hoa su khac biet nguon."),
        "osrm_route_match_status": ("METADATA","Trang thai tham chieu, chi doi soat."),
        "actual_travel_time": ("TARGET_SOURCE","Nhan proxy goc, sao chep sang target_eta_min."),
        "est_time_min": ("EXCLUDE_LEAKAGE","Bang nhan actual_travel_time o 10.558/10.558 mau."),
        "avg_speed_kmh": ("EXCLUDE_POTENTIAL_LEAKAGE","Co the tinh tu quang duong va nhan thoi gian."),
        "speed_recomputed": ("EXCLUDE_POTENTIAL_LEAKAGE","Toc do tinh lai co the chua nhan thoi gian."),
        "distance_km": ("EXCLUDE_UNRELIABLE","Quang duong ghi nhan co sai lech; dung OSRM lam tham chieu."),
        "route_name": ("EXCLUDE_REDUNDANT","Ten tuyen da dai dien bang route_id."),
        "time_slot": ("EXCLUDE_REDUNDANT","Nhom gio da dai dien bang gio, sin/cos va is_peak."),
        "date": ("EXCLUDE_SOURCE_CONFOUNDING","Ngay thu thap lien he voi nguon; giu timestamp trong metadata."),
        "departure_time": ("EXCLUDE_REDUNDANT","Da co departure_time_full va cac feature thoi gian."),
        "is_simulated": ("EXCLUDE_CONSTANT","Tat ca bang 0; khong chung minh nhan do that.")
    }
    for col in ["origin_lat","origin_lon","dest_lat","dest_lon"]:
        reason[col] = ("EXCLUDE_FIXED_ROUTE","Toa do co dinh theo route_id trong bai toan hien tai.")
    for col in ["map_time_min","map_time_low_min","map_time_high_min","map_time_mid_min",
                "no_traffic_time_min","historic_traffic_time_min","traffic_delay_min",
                "reported_arrival_time","status","status_ord","raw_est_time_min","clean_est_time_min",
                "raw_map_low_min","raw_map_high_min","clean_map_low_min","clean_map_high_min"]:
        reason[col] = ("EXCLUDE_POTENTIAL_LEAKAGE","Co the gan voi nhan/nguon hoac khong xac minh co san doc lap truoc chuyen.")
    for col in ["hour_sin","hour_cos","weekday_sin","weekday_cos"]:
        reason[col] = ("FEATURE_ENGINEERED","Sin/cos chu ky gio/thu; phep bien doi co dinh, khong fit.")
    reason["needs_review"] = ("METADATA","Co canh bao audit; co the dua tren nhan, khong dung lam feature.")
    reason["target_eta_min"] = ("TARGET","Nhan ETA proxy tu actual_travel_time.")
    reason["target_factor"] = ("TARGET","target_eta_min / osrm_time_min; chi la y, khong la X.")
    entries=[]
    for col in list(clean.columns)+[c for c in f.columns if c not in clean.columns]:
        role,why=reason.get(col,("EXCLUDE_AUDIT_OR_SOURCE","Cot nguon goc, doi soat hoac chua xac minh co san luc du bao."))
        entries.append({"column":col,"role":role,"in_output":col in f.columns,
                        "baseline_X":col in BASE_FEATURES,"engineered_X":col in ENGINEERED_FEATURES,"reason":why})
    audit=pd.DataFrame(entries)

    # Kiem tra de tranh dua nham cot vao X.
    def check(name,ok):
        return {"check":name,"status":"PASS" if bool(ok) else "FAIL"}
    checks=pd.DataFrame([
        check("rows_preserved",len(f)==len(clean)),
        check("trip_ids_preserved",f.trip_id.equals(clean.trip_id)),
        check("routes_preserved",f.route_id.nunique()==clean.route_id.nunique()==13),
        check("review_count_preserved",int(f.needs_review.sum())==len(review_ids)),
        check("feature_columns_unique",len(FEATURE_COLUMNS)==len(set(FEATURE_COLUMNS))),
        check("feature_target_metadata_disjoint",not(set(FEATURE_COLUMNS)&set(TARGETS+METADATA))),
        check("feature_values_present",not f[FEATURE_COLUMNS].isna().any().any()),
        check("feature_numeric_finite",np.isfinite(f[[c for c in FEATURE_COLUMNS if c!="route_id"]]).all().all()),
        check("targets_valid",np.isfinite(f[TARGETS]).all().all() and f[TARGETS].gt(0).all().all()),
        check("target_eta_preserved",np.allclose(f.target_eta_min,clean.actual_travel_time)),
        check("eta_reconstructed",np.allclose(f.target_factor*f.osrm_time_min,f.target_eta_min)),
        check("hour_cycle_unit_norm",np.allclose(f.hour_sin**2+f.hour_cos**2,1)),
        check("weekday_cycle_unit_norm",np.allclose(f.weekday_sin**2+f.weekday_cos**2,1)),
        check("no_est_time_min_in_X_or_output","est_time_min" not in f.columns)
    ])
    if checks.status.eq("FAIL").any():
        raise ValueError("Kiem tra feature that bai: "+", ".join(checks.loc[checks.status.eq("FAIL"),"check"]))
    return f,schema,audit,checks


def print_features(f,schema,checks):
    print("===== 06. FEATURE ENGINEERING =====")
    print("So dong:",len(f),"| So tuyen:",f.route_id.nunique(),"| So cot dau ra:",len(f.columns))
    print("Can doi soat (metadata):",int(f.needs_review.sum()))
    print("\nBo co ban:",len(schema["baseline_features"]),"feature:",", ".join(schema["baseline_features"]))
    print("Bo cai tien:",len(schema["engineered_features"]),"feature:",", ".join(schema["engineered_features"]))
    print("Ma hoa route_id sau khi chia tap, khong dung ma so R1=1, R2=2...")
    print("\n===== HAI NHAN DICH (KHONG DUNG LAM FEATURE) =====")
    print(f[TARGETS].describe().round(4).to_string())
    print("\n===== VI DU 5 MAU DAU =====")
    print(f[["trip_id","route_id","hour","day_of_week","hour_sin","hour_cos",
             "weekday_sin","weekday_cos","osrm_time_min","target_eta_min","target_factor"]].head().round(4).to_string(index=False))
    print("\n===== KIEM TRA FEATURE =====")
    print(checks.to_string(index=False))
    print("Tong PASS:",int(checks.status.eq("PASS").sum()),"/",len(checks))
    print("\nKet luan: Chua fit encoder, chua chia tap, chua huan luyen. Giup ngan ro ri du lieu; canh bao nghiep vu van con.")


if __name__ == "__main__":
    root=Path(__file__).resolve().parents[1]
    out=root/"ml_workshop"/"output"
    validation=pd.read_csv(out/"04_validation_report.csv")
    if validation.status.eq("FAIL").any():
        raise ValueError("Buoc 04 co FAIL; can doi soat truoc khi tiep tuc")
    clean=pd.read_csv(out/"03_trips_cleaned.csv",low_memory=False)
    review=pd.read_csv(out/"04_qc_review.csv",low_memory=False)
    f,schema,audit,checks=build_features(clean,set(review.trip_id))
    print_features(f,schema,checks)
    out.mkdir(parents=True,exist_ok=True)
    for filename,table in {"06_model_features.csv":f,"06_column_audit.csv":audit,"06_feature_checks.csv":checks}.items():
        table.to_csv(out/filename,index=False,encoding="utf-8-sig")
        print("Da xuat:",out/filename)
    schema_path=out/"06_feature_schema.json"
    schema_path.write_text(json.dumps(schema,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Da xuat:",schema_path)
