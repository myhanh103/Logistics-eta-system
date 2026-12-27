"""08 - Train-only experiments for the ETA workshop. No test predictions/evaluation."""
from pathlib import Path
import hashlib
import json
import platform
import time

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

PROTOCOLS = ("period", "global")
FEATURE_SETS = {
    "basic": ["route_id", "osrm_distance_km", "osrm_time_min",
              "hour", "day_of_week", "is_peak", "is_weekend"],
    "cyclical": ["route_id", "osrm_distance_km", "osrm_time_min",
                 "hour_sin", "hour_cos", "weekday_sin", "weekday_cos",
                 "is_peak", "is_weekend"],
}
TARGETS = {"direct": "target_eta_min", "factor": "target_factor"}
RF_PARAMS = dict(n_estimators=200, max_depth=12, min_samples_leaf=5,
                 max_features=1.0, random_state=42, n_jobs=2)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_pipeline(columns):
    # All learned preprocessing is inside the pipeline fitted on training rows.
    preprocess = ColumnTransformer([
        ("route", OneHotEncoder(handle_unknown="ignore"), ["route_id"]),
        ("num", "passthrough", [c for c in columns if c != "route_id"]),
    ], remainder="drop")
    return Pipeline([("preprocess", preprocess),
                     ("rf", RandomForestRegressor(**RF_PARAMS))])


def predict_eta(model, frame, columns, target):
    pred = np.asarray(model.predict(frame[columns]), dtype=float)
    if target == "target_factor":
        pred = pred * frame["osrm_time_min"].to_numpy(dtype=float)
    return pred


def train_models(train_sets, schema, membership, split_checks):
    """Fit four RF configurations per protocol plus two baseline definitions."""
    forbidden = set(schema["metadata_columns"] + schema["target_columns"])
    if (FEATURE_SETS["basic"] != schema["baseline_features"] or
            FEATURE_SETS["cyclical"] != schema["engineered_features"] or
            set(TARGETS.values()) != set(schema["target_columns"]) or
            any(set(cols) & forbidden for cols in FEATURE_SETS.values())):
        raise ValueError("Schema feature/target khong khop buoc 06")
    if len(split_checks) != 23 or not split_checks.status.eq("PASS").all():
        raise ValueError("Buoc 07 chua dat 23/23")
    if not membership.trip_id.is_unique:
        raise ValueError("Membership trung ID")
    models, baselines, report, checks, spec_rows = {}, {}, [], [], []

    def check(protocol, name, ok):
        checks.append({"protocol": protocol, "check": name,
                       "status": "PASS" if bool(ok) else "FAIL"})
        if not ok:
            raise ValueError(f"{protocol}: {name} FAIL")

    for protocol in PROTOCOLS:
        train = train_sets[protocol]
        expected_ids = set(membership.loc[
            membership[f"{protocol}_split"].eq("train"), "trip_id"])
        cols_union = sorted(set().union(*map(set, FEATURE_SETS.values())))
        check(protocol, "training_ids_match_membership",
              train.trip_id.is_unique and set(train.trip_id) == expected_ids)
        check(protocol, "feature_allowlists_disjoint_from_target_metadata",
              all(not (set(cols) & forbidden) for cols in FEATURE_SETS.values()))
        check(protocol, "all_training_values_present",
              not train[cols_union + list(TARGETS.values())].isna().any().any())
        nums = train[[c for c in cols_union if c != "route_id"] + list(TARGETS.values())].to_numpy(float)
        check(protocol, "numeric_values_finite", np.isfinite(nums).all())
        check(protocol, "positive_targets_and_osrm",
              train[["osrm_time_min", "osrm_distance_km", *TARGETS.values()]].gt(0).all().all())
        check(protocol, "eta_factor_consistent",
              np.allclose(train.target_eta_min, train.target_factor * train.osrm_time_min,
                          rtol=1e-8, atol=1e-8))
        truth = train.target_eta_min.to_numpy(dtype=float)
        route_means = train.groupby("route_id")["target_eta_min"].mean().to_dict()
        global_mean = float(train.target_eta_min.mean())
        baselines[protocol] = {
            "baseline_osrm": "ETA = osrm_time_min (no fit)",
            "baseline_route_mean": {"route_mean_eta_min": route_means,
                                    "fallback_global_mean_eta_min": global_mean},
        }

        def row(name, features, target, predictions, seconds, encoded_features=None):
            predictions = np.asarray(predictions, dtype=float)
            check(protocol, name + "_predictions_valid",
                  predictions.shape == truth.shape and np.isfinite(predictions).all()
                  and (predictions > 0).all())
            report.append({
                "protocol": protocol, "model": name, "target": target,
                "train_samples": len(train), "train_routes": train.route_id.nunique(),
                "review_rows": int(train.needs_review.sum()),
                "input_features": len(features),
                "encoded_features": encoded_features,
                "train_mae_min": float(np.abs(truth - predictions).mean()),
                "fit_seconds": float(seconds),
            })
        row("baseline_osrm", ["osrm_time_min"], "none", train.osrm_time_min, 0, 1)
        row("baseline_route_mean", ["route_id"], "target_eta_min",
            train.route_id.map(route_means), 0)
        for feature_key, features in FEATURE_SETS.items():
            for target_key, target in TARGETS.items():
                name = f"rf_{feature_key}_{target_key}"
                model = make_pipeline(features)
                start = time.perf_counter()
                model.fit(train[features], train[target])
                seconds = time.perf_counter() - start
                fitted = model.named_steps["preprocess"]
                categories = fitted.named_transformers_["route"].categories_[0]
                check(protocol, name + "_encoder_matches_train",
                      set(categories) == set(train.route_id))
                check(protocol, name + "_only_allowed_input",
                      list(model.feature_names_in_) == features)
                width = len(fitted.get_feature_names_out())
                row(name, features, target, predict_eta(model, train, features, target),
                    seconds, width)
                models[(protocol, name)] = model
                spec_rows.append({
                    "protocol": protocol, "model": name,
                    "feature_columns": features, "target": target,
                    "filename": f"08_{protocol}_{name}.joblib",
                    "encoded_feature_count": width,
                })
    return models, baselines, pd.DataFrame(report), pd.DataFrame(checks), spec_rows


def print_training(report, checks):
    print("===== 08. MODEL TRAINING =====")
    print("Chi fit train; KHONG tinh MAE test, KHONG chon model bang test.")
    print("RF params:", json.dumps(RF_PARAMS))
    print("RF configurations per protocol: 4 | Baselines: 2")
    display = report[["protocol", "model", "target", "train_samples",
                      "input_features", "encoded_features", "train_mae_min", "fit_seconds"]].copy()
    print(display.round({"train_mae_min": 4, "fit_seconds": 2}).to_string(index=False))
    print("\n===== KIEM TRA TRAINING =====")
    print(checks.to_string(index=False))
    print(f"Tong PASS: {checks.status.eq('PASS').sum()} / {len(checks)}")
    print("MAE TRAIN chi de kiem tra qua trinh fit; KHONG phai sai so du bao.")
    print("Nhan ETA la proxy ban do; chua danh gia xe that.")


def save_training(output, models, baselines, report, checks, specs, train_sets,
                  split_dir, schema):
    output.mkdir(parents=True, exist_ok=True)
    # Save only workshop artifacts, never overwrite deployed model files.
    for spec in specs:
        key = (spec["protocol"], spec["model"])
        path = output / spec["filename"]
        joblib.dump(models[key], path, compress=3)
        # Round-trip test on TRAIN only; never open untrusted joblib.
        restored = joblib.load(path)
        sample = train_sets[key[0]].head(10)
        np.testing.assert_allclose(
            predict_eta(restored, sample, spec["feature_columns"], spec["target"]),
            predict_eta(models[key], sample, spec["feature_columns"], spec["target"]))
        spec["sha256"] = sha256(path)
    report.to_csv(output / "08_training_summary.csv", index=False, encoding="utf-8-sig")
    checks.to_csv(output / "08_training_checks.csv", index=False, encoding="utf-8-sig")
    (output / "08_baselines.json").write_text(
        json.dumps(baselines, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {
        "protocols": list(PROTOCOLS), "rf_params": RF_PARAMS,
        "versions": {"python": platform.python_version(), "sklearn": sklearn.__version__,
                     "numpy": np.__version__, "pandas": pd.__version__, "joblib": joblib.__version__},
        "train_files_sha256": {p: sha256(split_dir / f"07_train_{p}.csv") for p in PROTOCOLS},
        "split_manifest_sha256": sha256(split_dir / "07_split_manifest.json"),
        "split_membership_sha256": sha256(split_dir / "07_split_membership.csv"),
        "feature_schema": schema, "models": specs,
        "baseline_file": "08_baselines.json",
        "baseline_file_sha256": sha256(output / "08_baselines.json"),
        "selection_rule": "Fixed hyperparameters; no tuning or model selection using test.",
        "test_used": False,
        "warning": "Map proxy labels; training MAE is not generalization; all flagged rows retained.",
    }
    (output / "08_training_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nDa luu va kiem tra reload 8 Random Forest pipelines.")
    for name in ["08_training_summary.csv", "08_training_checks.csv", "08_baselines.json",
                 "08_training_manifest.json"]:
        print("Da xuat:", output / name)
    print("Thu muc model:", output)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    split_dir = root / "output" / "07_splits"
    output = root / "output" / "08_training"
    manifest = json.loads((split_dir / "07_split_manifest.json").read_text(encoding="utf-8"))
    schema = manifest["feature_schema"]
    membership = pd.read_csv(split_dir / "07_split_membership.csv")
    split_checks = pd.read_csv(split_dir / "07_split_checks.csv")
    train_sets = {p: pd.read_csv(split_dir / f"07_train_{p}.csv") for p in PROTOCOLS}
    models, baselines, report, checks, specs = train_models(train_sets, schema, membership, split_checks)
    print_training(report, checks)
    save_training(output, models, baselines, report, checks, specs, train_sets, split_dir, schema)
    print("Ket thuc: chua doc test CSV, chua tinh MAE test, chua thay doi model web.")
