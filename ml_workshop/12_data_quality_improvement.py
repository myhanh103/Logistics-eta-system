"""Step 12: define data-improvement candidates on OLD TRAIN only; no fitting/test scoring."""
from pathlib import Path
import hashlib
import json
import math
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

PROTOCOLS_12 = ("period", "global")
LABELS_12 = ("map_estimate", "map_api_forecast", "map_api_live")
FLAGS_12 = ["recorded_below_straight", "osrm_below_straight", "distance_gap_gt20",
            "snap_gt100", "raw_clean_conflict", "paired_distance_gap_gt20", "endpoint_only"]
FLAG_COLS_12 = ["trip_id", "route_id", "label_type", "departure_time_full",
                "prior_review", "review_union"] + FLAGS_12
CANDIDATES_12 = {
    "pooled_control": LABELS_12,
    "qc_weighted": LABELS_12,
    "source_balanced": LABELS_12,
    "estimate_only": ("map_estimate",),
    "api_only": ("map_api_forecast", "map_api_live"),
    "forecast_only": ("map_api_forecast",),
    "live_only": ("map_api_live",),
}
VALIDATION_FRACTION_12 = 0.20


def sha12(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bool12(series):
    s = series.astype(str).str.strip().str.lower().map(
        {"true": True, "false": False, "1": True, "0": False, "1.0": True, "0.0": False})
    if s.isna().any():
        raise ValueError("Invalid QC flag: " + str(series.name))
    return s.astype(bool)


def time12(series):
    t = pd.to_datetime(series, format="mixed", errors="coerce")
    if t.isna().any():
        raise ValueError("Invalid departure_time_full")
    return t


def cutoff12(buckets):
    values = buckets.sort_values()
    n = math.ceil(len(values) * VALIDATION_FRACTION_12)
    if n < 1 or n >= len(values):
        raise ValueError("Not enough samples for inner validation")
    cut = values.iloc[-n]
    if not values.lt(cut).any():
        raise ValueError("Not enough earlier time buckets")
    return cut


def prepare_candidates12(train_sets, membership, flags, schema):
    """Returns common dev fit/val + CSV weight/membership plan, not seven copies of X."""
    checks, summary, by_source, policies, coverage, dev_membership = [], [], [], [], [], []
    datasets = {}
    manifest = {
        "stage": "development_only",
        "validation_fraction_per_available_label": VALIDATION_FRACTION_12,
        "bucket_minutes": 15,
        "original_test_status": "Already inspected in step 09: historical benchmark, not independent final test",
        "future_evaluation": "Freeze decisions on dev validation; collect a new untouched later holdout for final evaluation",
        "global_validation_scope": "Only later TomTom rows inside old global train; October is fit only",
        "period_validation_scope": "Chronology within October and December separately, not strict future prediction",
        "qc_weight_rule": "0.25 physical impossibility; 0.5 distance/snap/raw-clean/pair conflict; 0.75 endpoint-only; else 1.0; priority in that order. Fixed hypotheses, not probabilities.",
        "source_weight_rule": "Fit-only count balancing: N/(number of label types * count of label_type). Equal total mass per source.",
        "excluded_from_X": ["label_type", "data_source", "sample_weight", "QC flags", "target columns", "all other metadata"],
        "comparison_rule": "For each label task compare pooled variants and applicable source-only variants on identical validation trip_ids; unweighted MAE in minutes. Do not select by old test.",
        "no_automatic_corrections": "Keep ETA, OSRM distance/time, original dataset and raw files; do not append unmerged raw or assert route geometry.",
        "feature_schema": schema, "candidates": {k: list(v) for k, v in CANDIDATES_12.items()},
        "inner_cutoffs": {}
    }

    def check(p, name, condition, note="", warning=False):
        ok = bool(condition)
        checks.append({"protocol": p, "check": name,
                       "status": "PASS" if ok else ("WARN" if warning else "FAIL"), "note": note})
        if not ok and not warning:
            raise ValueError(f"{p}: {name} FAIL | {note}")

    features = set(schema["baseline_features"] + schema["engineered_features"])
    targets = set(schema["target_columns"])
    meta = set(schema["metadata_columns"])
    check("all", "feature_target_metadata_disjoint", not(features & (targets | meta | {"sample_weight", *FLAGS_12})))
    check("all", "membership_and_qc_unique_ids", membership.trip_id.is_unique and flags.trip_id.is_unique)
    check("all", "same_membership_qc_id_set", set(membership.trip_id) == set(flags.trip_id))
    for c in ["prior_review", "review_union"] + FLAGS_12:
        flags[c] = bool12(flags[c])
    for p in PROTOCOLS_12:
        train = train_sets[p].copy()
        old_train = membership.loc[membership[f"{p}_split"].eq("train")].copy()
        old_test_ids = set(membership.loc[membership[f"{p}_split"].eq("test"), "trip_id"])
        check(p, "old_train_exact_membership", train.trip_id.is_unique and set(train.trip_id) == set(old_train.trip_id))
        check(p, "old_test_disjoint", not(set(train.trip_id) & old_test_ids))
        check(p, "old_train_features_complete", (features | targets | meta).issubset(train.columns)
              and not train[list(features | targets | meta)].isna().any().any())
        check(p, "all_three_label_types_in_old_train", set(train.label_type) == set(LABELS_12))
        t = time12(train.departure_time_full)
        buckets = t.dt.floor("15min")
        label = train.label_type
        f = flags.set_index("trip_id").loc[train.trip_id].reset_index(drop=True)
        train = train.reset_index(drop=True)
        t = t.reset_index(drop=True)
        buckets = buckets.reset_index(drop=True)
        label = train.label_type
        check(p, "qc_metadata_matches_training",
              f.route_id.eq(train.route_id).all() and f.label_type.eq(label).all()
              and time12(f.departure_time_full).eq(t).all()
              and f.prior_review.eq(bool12(train.needs_review)).all())
        cuts_label = {s: cutoff12(buckets[label.eq(s)]) for s in LABELS_12}
        api_cut = min(cuts_label["map_api_forecast"], cuts_label["map_api_live"])
        manual_cut = cuts_label["map_estimate"] if p == "period" else None
        if p == "period":
            is_val = (label.eq("map_estimate") & buckets.ge(manual_cut)) | (
                label.ne("map_estimate") & buckets.ge(api_cut))
        else:
            is_val = buckets.ge(api_cut)
        manifest["inner_cutoffs"][p] = {"estimate": str(manual_cut) if manual_cut is not None else None,
                                          "tomtom_shared": str(api_cut)}
        fit, val = train.loc[~is_val].copy(), train.loc[is_val].copy()
        check(p, "dev_nonempty_disjoint_full_old_train",
              len(fit)>0 and len(val)>0 and len(fit)+len(val)==len(train)
              and not(set(fit.trip_id)&set(val.trip_id)))
        check(p, "no_dev_bucket_overlap", not(set(buckets[~is_val]) & set(buckets[is_val])))
        check(p, "dev_excludes_old_test_ids", not((set(fit.trip_id)|set(val.trip_id))&old_test_ids))
        if p == "period":
            for phase, mask in [("estimate", label.eq("map_estimate")), ("tomtom", label.ne("map_estimate"))]:
                check(p, "inner_chronology_"+phase, t[mask & ~is_val].max() < t[mask & is_val].min())
        else:
            check(p, "inner_strict_global_chronology", t[~is_val].max() < t[is_val].min())
        check(p, "min_20pct_validation_per_evaluated_label",
              all((label.eq(s)&is_val).sum() >= math.ceil(label.eq(s).sum()*VALIDATION_FRACTION_12)
                  for s in LABELS_12 if p=="period" or s!="map_estimate"))
        check(p, "target_unchanged_and_factor_consistent",
              np.allclose(train.target_eta_min, train.osrm_time_min*train.target_factor, rtol=1e-8, atol=1e-8)
              and train[["target_eta_min","target_factor","osrm_time_min"]].gt(0).all().all())
        check(p, "validation_routes_known", set(val.route_id).issubset(set(fit.route_id)))
        check(p, "all_labels_available_for_validation", set(val.label_type)==set(LABELS_12),
              "Global validation is TomTom only; estimate-only is not scored in global." if p=="global" else "", warning=True)
        check(p, "all_routes_available_for_validation", val.route_id.nunique()==13,
              "Global validation covers 3 routes only." if p=="global" else "", warning=True)

        # QC uses ONLY fixed physical and route metadata flags, NOT target, residual,
        # actual ETA, target factor, or aggregate review_union (which can include label checks).
        physical = f.recorded_below_straight | f.osrm_below_straight
        conflicts = f[["distance_gap_gt20","snap_gt100","raw_clean_conflict","paired_distance_gap_gt20"]].any(axis=1)
        qc_w = pd.Series(np.select([physical, conflicts, f.endpoint_only], [0.25, 0.5, 0.75], default=1.0),
                         index=train.index)
        check(p, "qc_weights_fixed_positive", qc_w.isin([0.25,0.5,0.75,1.0]).all())
        m = train[["trip_id","route_id","label_type","departure_time_full"]].copy()
        m.insert(0,"protocol",p)
        m["subset"] = np.where(is_val,"validation","fit")
        m["review_union"] = f.review_union.astype(int)
        m["bucket_15min"] = buckets.dt.strftime("%Y-%m-%d %H:%M:%S")
        dev_membership.append(m)
        datasets[f"12_fit_{p}.csv"] = fit
        datasets[f"12_validation_{p}.csv"] = val
        ncounts = fit.label_type.value_counts()
        for s in LABELS_12:
            by_source.append({"protocol":p,"label_type":s,"old_train":int(label.eq(s).sum()),
                              "fit":int(fit.label_type.eq(s).sum()),"validation":int(val.label_type.eq(s).sum()),
                              "validation_routes":val.loc[val.label_type.eq(s),"route_id"].nunique()})
        for name, applicable in CANDIDATES_12.items():
            selected = fit.loc[fit.label_type.isin(applicable)]
            if name=="qc_weighted":
                weights = qc_w.loc[selected.index].to_numpy(float)
            elif name=="source_balanced":
                weights = selected.label_type.map(len(fit)/(len(ncounts)*ncounts)).to_numpy(float)
            else:
                weights = np.ones(len(selected))
            check(p, name+"_fit_ids_weights", len(selected)>0 and np.isfinite(weights).all()
                  and (weights>0).all() and set(selected.trip_id).issubset(set(fit.trip_id)))
            if name=="source_balanced":
                totals=pd.Series(weights,index=selected.index).groupby(selected.label_type).sum()
                check(p, "source_balanced_equal_weight_mass", np.allclose(totals.to_numpy(),len(fit)/3))
            if name=="qc_weighted":
                check(p, "qc_weighted_preserves_all_fit_ids", set(selected.trip_id)==set(fit.trip_id))
            a = selected[["trip_id","route_id","label_type"]].copy()
            a.insert(0,"candidate",name)
            a.insert(0,"protocol",p)
            a["sample_weight"] = weights
            policies.append(a)
            eligible = val[val.label_type.isin(applicable)]
            seen = set(selected.route_id)
            summary.append({"protocol":p,"candidate":name,"fit_rows":len(selected),
                            "fit_routes":selected.route_id.nunique(),"weight_sum":weights.sum(),
                            "effective_n":weights.sum()**2/np.square(weights).sum(),
                            "validation_rows":len(eligible),"validation_routes":eligible.route_id.nunique(),
                            "status":"READY" if len(eligible)>0 else "NO_VALIDATION_FOR_TASK"})
            for s in LABELS_12:
                sf=selected[selected.label_type.eq(s)]
                sv=val[val.label_type.eq(s)]
                applicable_task=s in applicable
                coverage.append({"protocol":p,"candidate":name,"label_type":s,
                                 "fit_label_rows":len(sf),"fit_label_routes":sf.route_id.nunique(),
                                 "fit_weight_sum":float(a.loc[a.label_type.eq(s),"sample_weight"].sum()),
                                 "validation_rows":len(sv) if applicable_task else 0,
                                 "validation_known_route_rows":int(sv.route_id.isin(seen).sum()) if applicable_task else 0,
                                 "task_applicable":applicable_task,
                                 "status":("NOT_APPLICABLE" if not applicable_task else
                                           "NO_VALIDATION" if len(sv)==0 else
                                           "READY" if sv.route_id.isin(seen).all() else "UNSEEN_ROUTES")})
        check(p, "no_target_or_qc_weight_in_features", "sample_weight" not in features
              and not(features & set(FLAGS_12 + ["prior_review", "review_union"])))
    tables = {**datasets, "12_dev_membership.csv":pd.concat(dev_membership,ignore_index=True),
              "12_candidate_fit_weights.csv":pd.concat(policies,ignore_index=True),
              "12_candidate_summary.csv":pd.DataFrame(summary),
              "12_dev_source_summary.csv":pd.DataFrame(by_source),
              "12_candidate_task_coverage.csv":pd.DataFrame(coverage),
              "12_quality_checks.csv":pd.DataFrame(checks)}
    return tables, manifest


def print12(tables, manifest):
    print("===== 12. DATA QUALITY IMPROVEMENT =====")
    print("Chi tao fit/validation TU TRAIN CU; KHONG doc nhan test, KHONG fit model.")
    for k,v in manifest["inner_cutoffs"].items():
        print(k, v)
    print("\n===== PHAN BO DEV FIT/VALIDATION =====")
    print(tables["12_dev_source_summary.csv"].to_string(index=False))
    print("\n===== PHUONG AN TAP FIT =====")
    print(tables["12_candidate_summary.csv"].round({"weight_sum":2,"effective_n":2}).to_string(index=False))
    print("\n===== KIEM TRA =====")
    c=tables["12_quality_checks.csv"]
    print(c.to_string(index=False))
    print("Tong PASS:",int(c.status.eq("PASS").sum()),"| WARN:",int(c.status.eq("WARN").sum()),"| FAIL:",int(c.status.eq("FAIL").sum()))
    print("Weights chi la gia thuyet co dinh, KHONG phai xac suat chinh xac.")
    print("Khong sua ETA/OSRM, khong bo dong khoi tap goc; model theo nguon chi danh gia dung loai nhan.")
    print("Test buoc 09 da xem, khong con la test doc lap cho quyet dinh moi.")


def plot12(tables):
    s=tables["12_dev_source_summary.csv"]
    fig,axes=plt.subplots(1,2,figsize=(11,4.2),sharey=True)
    for p,ax in zip(PROTOCOLS_12,axes):
        q=s[s.protocol.eq(p)]
        x=np.arange(len(q))
        ax.bar(x,q.fit,label="Dev fit",color="#2563eb")
        ax.bar(x,q.validation,bottom=q.fit,label="Validation",color="#f59e0b")
        ax.set_xticks(x,["Estimate","Forecast","Live"])
        ax.set_title(p.capitalize()+" — old train only")
        ax.grid(axis="y",alpha=.2)
        for i,(_,row) in enumerate(q.iterrows()):
            ax.text(i,row.fit+row.validation+70,str(int(row.fit+row.validation)),ha="center",fontsize=9)
    axes[0].set_ylim(0, float(s.old_train.max())*1.12)
    axes[0].set_ylabel("Samples")
    axes[1].legend(loc="upper right")
    fig.suptitle("Development split by label source (old test unchanged)")
    fig.tight_layout()
    return fig


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    output = root/"ml_workshop"/"output"
    split = output/"07_splits"
    qc = output/"11_route_quality_review"
    out = output/"12_data_quality_improvement"
    paths = [output/"06_feature_schema.json",split/"07_split_membership.csv",
             split/"07_split_checks.csv",qc/"11_row_quality_flags.csv",qc/"11_quality_checks.csv",
             *[split/f"07_train_{p}.csv" for p in PROTOCOLS_12],
             *[split/f"07_test_{p}.csv" for p in PROTOCOLS_12]]
    before={str(p.relative_to(output)):sha12(p) for p in paths}  # test bytes only for integrity
    if not pd.read_csv(split/"07_split_checks.csv").status.eq("PASS").all():
        raise ValueError("Step 07 not passed")
    if pd.read_csv(qc/"11_quality_checks.csv").status.eq("FAIL").any():
        raise ValueError("Step 11 has FAIL")
    schema=json.loads(paths[0].read_text(encoding="utf-8"))
    membership=pd.read_csv(paths[1],low_memory=False)
    flags=pd.read_csv(qc/"11_row_quality_flags.csv",usecols=FLAG_COLS_12,low_memory=False)
    train_sets={p:pd.read_csv(split/f"07_train_{p}.csv",low_memory=False) for p in PROTOCOLS_12}
    tables,manifest=prepare_candidates12(train_sets,membership,flags,schema)
    assert before=={str(p.relative_to(output)):sha12(p) for p in paths}
    manifest["input_sha256"]=before
    manifest["inputs_unchanged"]=True
    out.mkdir(parents=True,exist_ok=True)
    for name,table in tables.items():
        table.to_csv(out/name,index=False,encoding="utf-8-sig")
    fig=plot12(tables)
    fig.savefig(out/"12_dev_source_coverage.png",dpi=150,bbox_inches="tight")
    plt.close(fig)
    (out/"12_candidate_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    print12(tables,manifest)
    print("\nSHA256 input/test truoc-sau: KHONG THAY DOI.")
    for name in [*tables,"12_dev_source_coverage.png","12_candidate_manifest.json"]:
        print("Da xuat:",out/name)
