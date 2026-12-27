"""15. Final evaluation for submission: audit and summarize EXISTING evidence.

No new data, fitting, prediction, or website changes. The step-09 historical
test is not independent of the later research decisions or full refit.
Step-13 development validation was used for model selection; it is not a final
unseen test. Keep the previous prospective collection folder untouched.
"""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import numpy as np
import pandas as pd

PROTOCOLS = ("period", "global")
LABELS = ("map_estimate", "map_api_forecast", "map_api_live")
DESTINATION = "15_submission_evaluation"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    out = Path(__file__).resolve().parent / "output"
    checks, inputs = [], {}

    def require(name, condition):
        checks.append({"check": name, "status": "PASS" if condition else "FAIL"})
        if not condition:
            raise ValueError(name + " FAIL. Check prior step outputs; do not silently change data.")

    def track(rel):
        rel = str(rel).replace("\\", "/")
        path = out / rel
        if not path.is_file():
            raise FileNotFoundError(f"Missing prior output: {path}")
        inputs[rel] = sha(path)
        return path

    def read(rel):
        return pd.read_csv(track(rel), low_memory=False)

    def load(rel):
        return json.loads(track(rel).read_text(encoding="utf-8"))

    def verify_hashes(mapping, prefix=""):
        require("nonempty_hash_manifest_" + (prefix or "inputs"), bool(mapping))
        for name, digest in mapping.items():
            rel = prefix + str(name).replace("\\", "/")
            require("sha256_" + rel, sha(track(rel)) == digest)

    s09 = "09_evaluation/"
    s13 = "13_retraining_validation/"
    s14 = "14_model_selection/"
    m09 = load(s09 + "09_evaluation_manifest.json")
    m13 = load(s13 + "13_retraining_manifest.json")
    m14 = load(s14 + "14_frozen_manifest.json")
    require("development_and_frozen_stage", m13["stage"] == "development_only"
            and m14["stage"] == "FROZEN_PENDING_NEW_HOLDOUT"
            and m13["input_unchanged"] and m14["input_unchanged"]
            and not m14["future_holdout_evaluated"])
    verify_hashes(m14["input_sha256"])
    verify_hashes(m14["model_sha256"], s14)
    verify_hashes(m14["frozen_auxiliary_sha256"], s14)
    require("original_training_manifest", sha(track("08_training/08_training_manifest.json"))
            == m09["training_manifest_sha256"])
    for p in PROTOCOLS:
        require("historical_test_hash_" + p,
                sha(track(f"07_splits/07_test_{p}.csv")) == m09["test_files_sha256"][p])
    for rel in (s09 + "09_evaluation_checks.csv", s13 + "13_validation_checks.csv",
                s14 + "14_selection_checks.csv"):
        d = read(rel)
        require("previous_checks_" + rel, len(d) > 0 and d.status.eq("PASS").all())

    old_pred = read(s09 + "09_predictions.csv")
    dev_pred = read(s13 + "13_validation_predictions.csv")
    historical_logged = read(s09 + "09_overall_metrics.csv")
    dev_logged = read(s13 + "13_validation_by_source.csv")
    selected = read(s14 + "14_selection_evidence.csv")
    refit = read(s14 + "14_refit_summary.csv")
    full = read("06_model_features.csv")
    require("historical_membership", full.trip_id.is_unique
            and len(full) == m14["historical_rows"]
            and set(full.label_type) == set(LABELS))
    membership = read("07_splits/07_split_membership.csv")

    def validate_predictions(pred, stage, logs, keys):
        require(stage + "_unique_keys", not pred.duplicated(["protocol", "model", "trip_id"]).any())
        require(stage + "_protocols", set(pred.protocol) == set(PROTOCOLS))
        v = pred[["predicted_eta_min", "target_eta_min", "abs_error_min"]].to_numpy(float)
        require(stage + "_finite_positive", np.isfinite(v).all() and (v[:, :2] > 0).all())
        require(stage + "_error_consistency", np.allclose(v[:, 2], np.abs(v[:, 0] - v[:, 1]),
                                                         rtol=1e-9, atol=1e-9))
        rows = []
        for p in PROTOCOLS:
            is_old = stage == "historical_test"
            file = (f"07_splits/07_test_{p}.csv" if is_old else
                    f"12_data_quality_improvement/12_validation_{p}.csv")
            ref = read(file).set_index("trip_id")
            require(stage + "_" + p + "_unique_reference", ref.index.is_unique)
            old_train_ids = set(membership.loc[membership[p + "_split"].eq("train"), "trip_id"])
            if is_old:
                require(p + "_original_holdout_no_overlap", not (set(ref.index) & old_train_ids))
            else:
                fit = read(f"12_data_quality_improvement/12_fit_{p}.csv")
                require(p + "_validation_inside_old_train",
                        set(ref.index).issubset(old_train_ids)
                        and set(fit.trip_id).issubset(old_train_ids)
                        and not (set(ref.index) & set(fit.trip_id)))
            pr = pred[pred.protocol.eq(p)]
            expected_models = (set(m09["models"]) if is_old else
                               set(m13["candidates"]) | {"baseline_osrm", "baseline_pooled_route_mean",
                                                          "baseline_task_route_median"})
            if not is_old:
                expected_models = {n for n in expected_models if n not in m13["candidates"]
                                   or set(m13["candidates"][n]) & set(ref.label_type)}
            require(stage + "_" + p + "_model_set", set(pr.model) == expected_models)
            for name, g in pr.groupby("model"):
                applicable = (ref[ref.label_type.isin(m13["candidates"][name])]
                              if not is_old and name in m13["candidates"] else ref)
                require(f"{stage}_{p}_{name}_same_ids", len(g) == len(applicable)
                        and set(g.trip_id) == set(applicable.index))
                aligned = applicable.loc[g.trip_id]
                require(f"{stage}_{p}_{name}_same_targets",
                        list(aligned.route_id) == list(g.route_id)
                        and list(aligned.label_type) == list(g.label_type)
                        and np.allclose(aligned.target_eta_min, g.target_eta_min, rtol=1e-9, atol=1e-9))
                # Only show "all" for models evaluated on the entire split.
                groups = list(g.groupby("label_type"))
                if len(g) == len(ref):
                    groups += [("all", g)]
                for label, subset in groups:
                    error = (subset.predicted_eta_min - subset.target_eta_min).to_numpy(float)
                    ae = np.abs(error)
                    rows.append(dict(stage=stage, protocol=p, label_type=label, model=name,
                                     samples=len(subset), routes=subset.route_id.nunique(),
                                     mae_min=ae.mean(), rmse_min=np.sqrt(np.mean(error**2)),
                                     bias_min=error.mean(), p90_ae_min=np.quantile(ae, .9),
                                     within_5_pct=(ae <= 5).mean() * 100,
                                     within_10_pct=(ae <= 10).mean() * 100))
        result = pd.DataFrame(rows)
        comparable = result.loc[result.label_type.eq("all") if stage == "historical_test"
                                else result.label_type.ne("all")]
        require(stage + "_logged_keys", not logs.duplicated(keys).any()
                and set(map(tuple, comparable[keys].to_numpy())) == set(map(tuple, logs[keys].to_numpy())))
        joined = logs.merge(comparable, on=keys, suffixes=("_log", "_calc"), validate="one_to_one")
        for col in ("samples", "mae_min", "rmse_min", "bias_min", "p90_ae_min", "within_5_pct"):
            require(stage + "_reproduced_" + col,
                    np.allclose(joined[col + "_log"], joined[col + "_calc"], rtol=1e-8, atol=1e-8))
        return result

    old = validate_predictions(old_pred, "historical_test", historical_logged, ["protocol", "model"])
    dev = validate_predictions(dev_pred, "development_validation", dev_logged,
                               ["protocol", "label_type", "model"])

    # Controlled comparison: identical validation IDs and protocol, not step09 vs step13.
    rows = []
    expected_tasks = set(map(tuple, dev.loc[dev.label_type.ne("all"), ["protocol", "label_type"]]
                             .drop_duplicates().to_numpy()))
    require("selection_coverage", set(map(tuple, selected[["protocol", "label_type"]].to_numpy()))
            == expected_tasks and not selected.duplicated(["protocol", "label_type"]).any())
    for row in selected.itertuples(index=False):
        g = dev[(dev.protocol == row.protocol) & (dev.label_type == row.label_type)].set_index("model")
        selected_model = m14["tasks"][row.label_type]["model"]
        require(f"selected_task_{row.protocol}_{row.label_type}", row.winner == selected_model)
        pooled, winner, baseline = g.loc["pooled_control"], g.loc[selected_model], g.loc[row.best_baseline]
        require(f"selection_metrics_{row.protocol}_{row.label_type}",
                pooled.samples == winner.samples == baseline.samples == row.samples
                and np.allclose([winner.mae_min, pooled.mae_min, baseline.mae_min],
                                [row.mae_min, row.pooled_mae_min, row.baseline_mae_min], rtol=1e-8, atol=1e-8))
        reduction = 100 * (pooled.mae_min - winner.mae_min) / pooled.mae_min
        require(f"selection_reduction_{row.protocol}_{row.label_type}",
                np.isclose(reduction, row.reduction_vs_pooled_pct, rtol=1e-8, atol=1e-8))
        rows.append(dict(protocol=row.protocol, label_type=row.label_type, samples=int(winner.samples),
                         routes=int(winner.routes), selected_model=selected_model,
                         pooled_mae_min=pooled.mae_min, selected_mae_min=winner.mae_min,
                         reduction_min=pooled.mae_min - winner.mae_min, reduction_pct=reduction,
                         pooled_rmse_min=pooled.rmse_min, selected_rmse_min=winner.rmse_min,
                         best_baseline=row.best_baseline, baseline_mae_min=baseline.mae_min,
                         selected_bias_min=winner.bias_min, selected_p90_ae_min=winner.p90_ae_min,
                         selected_within_5_pct=winner.within_5_pct,
                         evidence_status="DEVELOPMENT_VALIDATION_NOT_FINAL_TEST"))
    comparison = pd.DataFrame(rows)

    registry = []
    for label in LABELS:
        task = m14["tasks"][label]
        r = refit.loc[refit.model.eq(task["model"])]
        require("unique_refit_" + label, len(r) == 1)
        r = r.iloc[0]
        fit_labels = r.training_label_types.split(";")
        d = full[full.label_type.isin(fit_labels)]
        require("refit_coverage_" + label, len(d) == r.fit_rows
                and set(d.route_id) == set(task["supported_routes"]))
        registry.append(dict(label_type=label, selected_model=task["model"], fit_rows=int(r.fit_rows),
                             routes=int(r.fit_routes), training_label_types=r.training_label_types,
                             supported_routes=";".join(task["supported_routes"]),
                             artifact=task["artifact"], independent_test="NOT_EVALUATED",
                             status="FROZEN_CANDIDATE_NOT_DEPLOYED"))

    require("inputs_unchanged_before_export", all(sha(out / r) == h for r, h in inputs.items()))
    dest = out / DESTINATION
    dest.mkdir(parents=True, exist_ok=True)
    tables = {"15_historical_test_metrics.csv": old, "15_development_validation_metrics.csv": dev,
              "15_same_validation_comparison.csv": comparison, "15_model_registry.csv": pd.DataFrame(registry),
              "15_evaluation_checks.csv": pd.DataFrame(checks)}
    for name, table in tables.items():
        table.to_csv(dest / name, index=False, encoding="utf-8-sig")
    manifest = dict(stage="SUBMISSION_EVIDENCE_COMPLETE_NEW_HOLDOUT_PENDING",
                    created_at_utc=datetime.now(timezone.utc).isoformat(),
                    frozen_at_utc=m14["frozen_at_utc"], historical_rows=len(full),
                    historical_test="Step 09 archived predictions before historical refit; not a new final test.",
                    development_validation="Step 13 same-ID comparison; used in Step 14 selection.",
                    final_frozen_test="NOT_EVALUATED", measured_vehicle_test="NOT_AVAILABLE",
                    new_predictions=False, refit=False, website_changed=False,
                    input_sha256=inputs, output_sha256={n: sha(dest / n) for n in tables})
    (dest / "15_evaluation_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print("===== 15. FINAL EVALUATION / SUBMISSION =====")
    print("Historical test (before refit; Step 09):")
    print(old[old.label_type.eq("all")][["protocol", "model", "samples", "mae_min", "rmse_min"]]
          .round(4).to_string(index=False))
    print("\nSame validation IDs (Step 13; selected in Step 14):")
    print(comparison[["protocol", "label_type", "samples", "selected_model", "pooled_mae_min",
                      "selected_mae_min", "reduction_pct"]].round(4).to_string(index=False))
    print(f"\nChecks: {len(checks)} PASS | 0 FAIL")
    print("Frozen independent test: NOT_EVALUATED. No measured vehicle labels.")
    print("No new data, no new predictions, no training, no website overwrite.")
    print("Output:", dest)


if __name__ == "__main__":
    main()
