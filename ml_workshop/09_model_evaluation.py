"""09 - Evaluate frozen ETA workshop models on fixed holdouts; no refit or web changes."""
from pathlib import Path
import hashlib
import json

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import sklearn

PROTOCOLS = ("period", "global")
MODELS = ["baseline_osrm", "baseline_route_mean", "rf_basic_direct",
          "rf_basic_factor", "rf_cyclical_direct", "rf_cyclical_factor"]
DISPLAY = dict(zip(MODELS, ["OSRM", "Route Mean", "RF Basic Direct", "RF Basic Factor",
                           "RF Cyclical Direct", "RF Cyclical Factor"]))
SOURCE_ORDER = ["map_estimate", "map_api_forecast", "map_api_live"]
COLORS = ["#94a3b8", "#64748b", "#2563eb", "#60a5fa", "#0f766e", "#14b8a6"]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(ok, message):
    if not bool(ok):
        raise ValueError(message)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_frozen(output_dir):
    """Load only artifacts created locally in step 08. Never load untrusted joblib."""
    split_dir = output_dir / "07_splits"
    training_dir = output_dir / "08_training"
    manifest = read_json(training_dir / "08_training_manifest.json")
    require(manifest["test_used"] is False, "Training manifest: test_used must be false")
    require(manifest["versions"]["sklearn"] == sklearn.__version__,
            "scikit-learn version differs from training. Use same environment; do not silently retrain.")
    for filename, key in [("07_split_manifest.json", "split_manifest_sha256"),
                          ("07_split_membership.csv", "split_membership_sha256")]:
        require(digest(split_dir / filename) == manifest[key], f"Hash mismatch: {filename}")
    split_manifest = read_json(split_dir / "07_split_manifest.json")
    schema = manifest["feature_schema"]
    require(schema == split_manifest["feature_schema"], "Schema mismatch")
    for p in PROTOCOLS:
        require(digest(split_dir / f"07_train_{p}.csv") == manifest["train_files_sha256"][p],
                f"Train hash mismatch: {p}")
    require(manifest["baseline_file"] == "08_baselines.json", "Unexpected baseline filename")
    base_file = training_dir / manifest["baseline_file"]
    require(digest(base_file) == manifest["baseline_file_sha256"], "Baseline hash mismatch")
    baselines = read_json(base_file)
    training_checks = pd.read_csv(training_dir / "08_training_checks.csv")
    split_checks = pd.read_csv(split_dir / "07_split_checks.csv")
    require(len(training_checks) == 40 and training_checks.status.eq("PASS").all(),
            "Step 08 checks missing/failed")
    require(len(split_checks) == 23 and split_checks.status.eq("PASS").all(),
            "Step 07 checks missing/failed")
    specs, models = {}, {}
    for spec in manifest["models"]:
        p, name = spec["protocol"], spec["model"]
        require(p in PROTOCOLS and name in MODELS[2:], "Unexpected model")
        require((p, name) not in specs, "Duplicate model")
        require(spec["filename"] == f"08_{p}_{name}.joblib", "Unexpected model filename")
        path = training_dir / spec["filename"]
        require(digest(path) == spec["sha256"], f"Model hash mismatch: {path.name}")
        models[p, name] = joblib.load(path)
        specs[p, name] = spec
    require(set(specs) == {(p, m) for p in PROTOCOLS for m in MODELS[2:]}, "Missing model")
    trains = {p: pd.read_csv(split_dir / f"07_train_{p}.csv") for p in PROTOCOLS}
    tests = {p: pd.read_csv(split_dir / f"07_test_{p}.csv") for p in PROTOCOLS}
    member = pd.read_csv(split_dir / "07_split_membership.csv")
    features = pd.read_csv(output_dir / "06_model_features.csv")
    return trains, tests, member, features, schema, models, baselines, specs, manifest


def metrics(group):
    err = group["error_min"].to_numpy(float)
    ae = np.abs(err)
    return {"samples": len(group), "mae_min": ae.mean(),
            "rmse_min": np.sqrt(np.square(err).mean()),
            "median_ae_min": np.median(ae), "p90_ae_min": np.quantile(ae, .9),
            "max_ae_min": ae.max(), "bias_min": err.mean(),
            "within_5_pct": 100 * np.mean(ae <= 5),
            "within_10_pct": 100 * np.mean(ae <= 10)}


def aggregate(pred, group_cols):
    rows = []
    for keys, group in pred.groupby(group_cols, sort=False, dropna=False):
        if len(group_cols) == 1:
            keys = (keys,)
        rows.append({**dict(zip(group_cols, keys)), **metrics(group)})
    return pd.DataFrame(rows)


def evaluate_models(trains, tests, member, features, schema, models, baselines, specs):
    """All predictions use fitted models only. No fit calls, no model selection."""
    if isinstance(specs, list):
        specs = {(s["protocol"], s["model"]): s for s in specs}
    checks, all_predictions, train_rows = [], [], []
    forbidden = set(schema["metadata_columns"] + schema["target_columns"])
    expected_models = {(p, m) for p in PROTOCOLS for m in MODELS[2:]}
    require(set(models) == set(specs) == expected_models, "Missing or extra RF configuration")
    require(member.trip_id.is_unique and features.trip_id.is_unique and
            set(member.trip_id) == set(features.trip_id), "Invalid membership / feature IDs")
    source = features.set_index("trip_id")
    member_idx = member.set_index("trip_id")

    def check(p, name, ok):
        checks.append({"protocol": p, "check": name, "status": "PASS" if bool(ok) else "FAIL"})
        require(ok, f"{p}: {name} FAIL")

    def predict(p, name, frame):
        if name == "baseline_osrm":
            return frame.osrm_time_min.to_numpy(float)
        if name == "baseline_route_mean":
            b = baselines[p][name]
            return frame.route_id.map(b["route_mean_eta_min"]).fillna(
                b["fallback_global_mean_eta_min"]).to_numpy(float)
        spec = specs[p, name]
        columns = spec["feature_columns"]
        allowed = schema["baseline_features" if "basic" in name else "engineered_features"]
        target = "target_factor" if name.endswith("_factor") else "target_eta_min"
        require(columns == allowed and not set(columns) & forbidden and spec["target"] == target,
                f"Invalid feature/target spec: {p}/{name}")
        model = models[p, name]
        require(list(model.feature_names_in_) == columns, "Fitted model feature names mismatch")
        out = np.asarray(model.predict(frame[columns]), dtype=float)
        if target == "target_factor":
            out = out * frame.osrm_time_min.to_numpy(float)
        return out

    for p in PROTOCOLS:
        train, test = trains[p], tests[p]
        ids_train, ids_test = set(train.trip_id), set(test.trip_id)
        check(p, "train_test_membership_exact",
              train.trip_id.is_unique and test.trip_id.is_unique and
              ids_train == set(member.loc[member[f"{p}_split"].eq("train"), "trip_id"]) and
              ids_test == set(member.loc[member[f"{p}_split"].eq("test"), "trip_id"]))
        check(p, "no_trip_overlap_all_rows_preserved",
              not (ids_train & ids_test) and ids_train | ids_test == set(source.index))
        # Compare complete rows against the current upstream feature output, not just IDs.
        for subset, frame in [("train", train), ("test", test)]:
            got = frame.set_index("trip_id").sort_index()
            expected = source.loc[got.index].sort_index()
            pd.testing.assert_frame_equal(got, expected, check_dtype=False,
                                          check_exact=False, rtol=1e-10, atol=1e-10)
            check(p, subset + "_rows_match_feature_output", True)
            m = member_idx.loc[frame.trip_id]
            for c in ["route_id", "label_type", "departure_time_full", "needs_review"]:
                require(np.array_equal(frame[c].to_numpy(), m[c].to_numpy()), "Membership metadata mismatch")
        t1 = pd.to_datetime(train.departure_time_full, format="mixed")
        t2 = pd.to_datetime(test.departure_time_full, format="mixed")
        check(p, "no_15min_bucket_overlap", not set(t1.dt.floor("15min")) & set(t2.dt.floor("15min")))
        if p == "global":
            chronology = t1.max() < t2.min()
        else:
            chronology = all(t1[train.label_type.isin(labels)].max() <
                             t2[test.label_type.isin(labels)].min()
                             for labels in [["map_estimate"], ["map_api_forecast", "map_api_live"]])
        check(p, "chronology_matches_protocol", chronology)
        check(p, "test_routes_seen_in_train", set(test.route_id).issubset(set(train.route_id)))
        check(p, "finite_positive_test_targets",
              np.isfinite(test[["target_eta_min", "target_factor", "osrm_time_min"]].to_numpy(float)).all()
              and test[["target_eta_min", "target_factor", "osrm_time_min"]].gt(0).all().all()
              and np.allclose(test.target_eta_min, test.target_factor * test.osrm_time_min))
        b = baselines[p]["baseline_route_mean"]
        means = train.groupby("route_id").target_eta_min.mean()
        check(p, "route_mean_frozen_train_only",
              set(b["route_mean_eta_min"]) == set(means.index) and
              np.allclose(means.to_numpy(), means.index.map(b["route_mean_eta_min"]).to_numpy()) and
              np.isclose(b["fallback_global_mean_eta_min"], train.target_eta_min.mean()))
        for name in MODELS:
            yhat = predict(p, name, test)
            yhat_train = predict(p, name, train)
            check(p, name + "_predictions_valid",
                  yhat.shape == (len(test),) and yhat_train.shape == (len(train),) and
                  np.isfinite(yhat).all() and np.isfinite(yhat_train).all() and
                  (yhat > 0).all() and (yhat_train > 0).all())
            train_rows.append({"protocol": p, "model": name,
                               "train_mae_min": np.abs(yhat_train - train.target_eta_min.to_numpy(float)).mean()})
            d = test[["trip_id", "route_id", "label_type", "departure_time_full",
                      "needs_review", "osrm_route_match_status", "target_eta_min"]].copy()
            d.insert(0, "protocol", p)
            d.insert(1, "model", name)
            d["predicted_eta_min"] = yhat
            d["error_min"] = yhat - d.target_eta_min
            d["abs_error_min"] = d.error_min.abs()
            all_predictions.append(d)
        check(p, "same_test_samples_for_all_models", all(
            set(d.trip_id) == ids_test for d in all_predictions if d.protocol.iloc[0] == p))
    predictions = pd.concat(all_predictions, ignore_index=True)
    overall = aggregate(predictions, ["protocol", "model"]).merge(
        pd.DataFrame(train_rows), on=["protocol", "model"], validate="one_to_one")
    overall["test_minus_train_mae_min"] = overall.mae_min - overall.train_mae_min
    # Positive percentage/delta = candidate reduces MAE versus reference.
    comparison = []
    for p in PROTOCOLS:
        vals = overall[overall.protocol.eq(p)].set_index("model").mae_min
        pairs = [
            ("feature_effect_direct", "rf_basic_direct", "rf_cyclical_direct"),
            ("feature_effect_factor", "rf_basic_factor", "rf_cyclical_factor"),
            ("target_effect_basic", "rf_basic_direct", "rf_basic_factor"),
            ("target_effect_cyclical", "rf_cyclical_direct", "rf_cyclical_factor"),
        ] + [("vs_route_mean", "baseline_route_mean", m) for m in MODELS[2:]]
        for effect, ref, cand in pairs:
            delta = float(vals[ref] - vals[cand])
            comparison.append({"protocol": p, "comparison": effect, "reference": ref,
                               "candidate": cand, "reference_mae_min": vals[ref],
                               "candidate_mae_min": vals[cand], "mae_reduction_min": delta,
                               "mae_reduction_pct": 100 * delta / vals[ref] if vals[ref] else np.nan})
    tables = {
        "09_overall_metrics.csv": overall,
        "09_by_source.csv": aggregate(predictions, ["protocol", "model", "label_type"]),
        "09_by_route.csv": aggregate(predictions, ["protocol", "model", "route_id"]),
        "09_by_route_source.csv": aggregate(predictions, ["protocol", "model", "route_id", "label_type"]),
        "09_by_qc.csv": aggregate(predictions, ["protocol", "model", "needs_review"]),
        "09_by_osrm_match.csv": aggregate(predictions, ["protocol", "model", "osrm_route_match_status"]),
        "09_controlled_comparisons.csv": pd.DataFrame(comparison),
        "09_predictions.csv": predictions,
        "09_evaluation_checks.csv": pd.DataFrame(checks),
    }
    return tables


def make_evaluation_figures(tables):
    overall, by_source = tables["09_overall_metrics.csv"], tables["09_by_source.csv"]
    by_route, by_qc = tables["09_by_route.csv"], tables["09_by_qc.csv"]
    figures = {}
    axmax = overall.mae_min.max() * 1.18
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.2), dpi=140, sharex=True, sharey=True)
    for ax, p in zip(axes, PROTOCOLS):
        d = overall[overall.protocol.eq(p)].set_index("model").reindex(MODELS)
        bars = ax.barh([DISPLAY[m] for m in MODELS], d.mae_min, color=COLORS)
        ax.bar_label(bars, fmt="%.2f", padding=4, fontsize=9)
        ax.set_xlim(0, axmax)
        ax.set_title(f"{p.upper()} | n = {int(d.samples.iloc[0]):,}", fontweight="bold")
        ax.set_xlabel("MAE test (minutes)")
        ax.grid(axis="x", alpha=.15)
        ax.set_axisbelow(True)
    axes[0].invert_yaxis()
    fig.suptitle("Holdout MAE | Evaluate protocols separately", fontweight="bold")
    fig.tight_layout()
    figures["01_holdout_mae.png"] = fig

    def heatmaps(table, column, orders, title, filename):
        fig, axes = plt.subplots(1, 2, figsize=(13, 5.4), dpi=140,
                                 gridspec_kw={"width_ratios": [max(len(orders[0]), 3), max(len(orders[1]), 3)]},
                                 layout="constrained")
        vmax = table.mae_min.max()
        for ax, p, order in zip(axes, PROTOCOLS, orders):
            matrix = table[table.protocol.eq(p)].pivot(index="model", columns=column,
                                                       values="mae_min").reindex(index=MODELS, columns=order)
            values = matrix.to_numpy()
            cmap = plt.get_cmap("YlOrRd").copy()
            cmap.set_bad("#e5e7eb")
            im = ax.imshow(np.ma.masked_invalid(values), cmap=cmap, vmin=0, vmax=vmax, aspect="auto")
            ax.set_xticks(range(len(order)), labels=order, rotation=45, ha="right", fontsize=8)
            ax.set_yticks(range(len(MODELS)), labels=[DISPLAY[m] for m in MODELS], fontsize=8)
            for i in range(len(MODELS)):
                for j in range(len(order)):
                    v = values[i, j]
                    ax.text(j, i, "n/a" if not np.isfinite(v) else f"{v:.2f}",
                            ha="center", va="center", fontsize=7,
                            color="white" if np.isfinite(v) and v > vmax * .68 else "#111827")
            ax.set_title(p.upper(), fontweight="bold")
        fig.colorbar(im, ax=axes, label="MAE test (minutes)", shrink=.8)
        fig.suptitle(title, fontweight="bold")
        figures[filename] = fig
    heatmaps(by_source, "label_type", [SOURCE_ORDER, SOURCE_ORDER],
             "MAE by label source | n/a = no test samples", "02_mae_by_source.png")
    routes = [sorted(by_route.loc[by_route.protocol.eq(p), "route_id"].unique(),
                     key=lambda s: int(s[1:])) for p in PROTOCOLS]
    heatmaps(by_route, "route_id", routes, "MAE by route | different test coverage",
             "03_mae_by_route.png")
    heatmaps(by_qc, "needs_review", [[0, 1], [0, 1]],
             "MAE by QC flag | 0 = not flagged, 1 = needs review", "04_mae_by_qc.png")
    return figures


def print_evaluation(tables):
    overall = tables["09_overall_metrics.csv"]
    print("===== 09. MODEL EVALUATION =====")
    print("Chi predict voi model da fit; KHONG train lai, KHONG tinh chinh theo test.")
    cols = ["model", "samples", "train_mae_min", "mae_min", "rmse_min", "bias_min",
            "p90_ae_min", "within_5_pct", "within_10_pct"]
    for p in PROTOCOLS:
        d = overall[overall.protocol.eq(p)]
        print(f"\n===== TEST {p.upper()} =====")
        print(d[cols].round(4).to_string(index=False))
        print("MAE theo nguon (n/a = khong co mau test):")
        source = tables["09_by_source.csv"]
        print(source[source.protocol.eq(p)].pivot(index="model", columns="label_type",
              values="mae_min").reindex(index=MODELS, columns=SOURCE_ORDER).round(4).to_string())
        print("So mau test theo nguon:")
        print(source[source.protocol.eq(p) & source.model.eq("baseline_osrm")][
            ["label_type", "samples"]].to_string(index=False))
    print("\n===== SO SANH CO KIEM SOAT (duong = giam MAE) =====")
    print(tables["09_controlled_comparisons.csv"][["protocol", "comparison", "reference", "candidate",
          "mae_reduction_min", "mae_reduction_pct"]].round(4).to_string(index=False))
    checks = tables["09_evaluation_checks.csv"]
    print("\n===== KIEM TRA EVALUATION =====")
    print(checks.to_string(index=False))
    print(f"Tong PASS: {checks.status.eq('PASS').sum()} / {len(checks)}")
    print("Khong gop hai protocol; khong goi nhan proxy la thoi gian xe that.")
    print("Nhom QC khac nhau ve route/nguon, nen so sanh QC chi mang tinh mo ta.")


if __name__ == "__main__":
    output_dir = Path(__file__).resolve().parent / "output"
    trains, tests, member, features, schema, models, baselines, specs, manifest = load_frozen(output_dir)
    tables = evaluate_models(trains, tests, member, features, schema, models, baselines, specs)
    print_evaluation(tables)
    out = output_dir / "09_evaluation"
    out.mkdir(parents=True, exist_ok=True)
    for filename, table in tables.items():
        table.to_csv(out / filename, index=False, encoding="utf-8-sig")
        print("Da xuat:", out / filename)
    figures = make_evaluation_figures(tables)
    for filename, fig in figures.items():
        fig.savefig(out / filename, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        print("Da xuat:", out / filename)
    receipt = {
        "training_manifest_sha256": digest(output_dir / "08_training" / "08_training_manifest.json"),
        "test_files_sha256": {p: digest(output_dir / "07_splits" / f"07_test_{p}.csv") for p in PROTOCOLS},
        "protocols": list(PROTOCOLS), "models": MODELS,
        "metric_reference": "target_eta_min: estimated/forecast map time, NOT measured vehicle ETA",
        "bias_convention": "prediction minus map label; positive = overestimation",
        "rule": "No refit or test-based tuning. Report each holdout separately. Group metrics descriptive.",
    }
    (out / "09_evaluation_manifest.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print("Da xuat:", out / "09_evaluation_manifest.json")
    print("Ket thuc: KHONG ghi de model website, KHONG chon tham so theo test.")
