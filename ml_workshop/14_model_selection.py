"""Step 14: lock the validated label-specific policies, refit history for a NEW holdout.
Never score old test after refitting. Do not overwrite website models.
"""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import platform
import numpy as np
import pandas as pd
import joblib
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.preprocessing import OneHotEncoder
from sklearn.pipeline import Pipeline

LABELS_14 = ("map_estimate","map_api_forecast","map_api_live")
FEATURES_14 = ["route_id","osrm_distance_km","osrm_time_min","hour","day_of_week","is_peak","is_weekend"]
PARAMS_14 = dict(n_estimators=200,max_depth=12,min_samples_leaf=5,max_features=1.0,random_state=42,n_jobs=2)
POLICIES_14 = {
    "pooled_control":LABELS_14, "qc_weighted":LABELS_14, "source_balanced":LABELS_14,
    "estimate_only":("map_estimate",), "api_only":("map_api_forecast","map_api_live"),
    "forecast_only":("map_api_forecast",), "live_only":("map_api_live",),
}
BASELINES_14 = ("baseline_osrm","baseline_pooled_route_mean","baseline_task_route_median")
EXPECTED_WINNERS_14 = {"map_estimate":"estimate_only","map_api_forecast":"forecast_only","map_api_live":"api_only"}


def sha14(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def normalize_hashes14(mapping):
    normalized={str(k).replace("\\","/"):v for k,v in mapping.items()}
    if len(normalized)!=len(mapping):
        raise ValueError("Duplicate normalized paths")
    return normalized


def pipeline14():
    return Pipeline([
        ("preprocess",ColumnTransformer([
            ("route",OneHotEncoder(handle_unknown="ignore"),["route_id"]),
            ("num","passthrough",[c for c in FEATURES_14 if c!="route_id"])
        ],remainder="drop")),
        ("rf",RandomForestRegressor(**PARAMS_14))
    ])


def select14(output):
    """Selection uses only step-13 validation, before any full historical refit."""
    output=Path(output)
    prev=output/"13_retraining_validation"
    dev=output/"12_data_quality_improvement"
    checks=[]
    def check(name,ok):
        checks.append({"check":name,"status":"PASS" if bool(ok) else "FAIL"})
        if not ok:raise ValueError(name+" FAIL")
    manifest=json.loads((prev/"13_retraining_manifest.json").read_text(encoding="utf-8"))
    schema=json.loads((output/"06_feature_schema.json").read_text(encoding="utf-8"))
    check("previous_stage_and_configuration",manifest["stage"]=="development_only"
          and manifest["input_unchanged"] and manifest["features"]==FEATURES_14
          and schema["baseline_features"]==FEATURES_14 and manifest["target"]=="target_factor"
          and manifest["rf_params"]==PARAMS_14
          and manifest["candidates"]=={k:list(v) for k,v in POLICIES_14.items()})
    hashes=normalize_hashes14(manifest["input_sha256"])
    required={"06_feature_schema.json","07_splits/07_split_checks.csv","07_splits/07_split_membership.csv",
              "11_route_quality_review/11_quality_checks.csv","11_route_quality_review/11_row_quality_flags.csv",
              *[f"07_splits/07_{s}_{p}.csv" for s in ("train","test") for p in ("period","global")],
              *["12_data_quality_improvement/"+n for n in (
                  "12_candidate_manifest.json","12_fit_period.csv","12_validation_period.csv",
                  "12_fit_global.csv","12_validation_global.csv","12_dev_membership.csv",
                  "12_candidate_fit_weights.csv","12_candidate_summary.csv","12_dev_source_summary.csv",
                  "12_candidate_task_coverage.csv","12_quality_checks.csv")]}
    check("step13_input_manifest_exact",set(hashes)==required)
    check("step13_input_sha256",all(sha14(output/r)==d for r,d in hashes.items()))
    model_hashes=normalize_hashes14(manifest["model_sha256"])
    expected={f"dev_models/{p}__{n}.joblib" for p in ("period","global") for n in POLICIES_14
              if not(p=="global" and n=="estimate_only")}
    check("all_13_dev_model_hashes",set(model_hashes)==expected and
          all(sha14(prev/r)==d for r,d in model_hashes.items()))
    old_checks=pd.read_csv(prev/"13_validation_checks.csv")
    check("step13_checks_pass",len(old_checks)==220 and old_checks.status.eq("PASS").all())
    pred=pd.read_csv(prev/"13_validation_predictions.csv",low_memory=False)
    logged=pd.read_csv(prev/"13_validation_by_source.csv")
    leader_log=pd.read_csv(prev/"13_validation_leaders.csv")
    input_files=[prev/n for n in ("13_retraining_manifest.json","13_validation_predictions.csv",
                                 "13_validation_by_source.csv","13_validation_leaders.csv","13_validation_checks.csv")]
    check("validation_prediction_keys_unique",not pred.duplicated(["protocol","model","trip_id"]).any())
    check("validation_predictions_positive_finite",
          np.isfinite(pred[["predicted_eta_min","target_eta_min","abs_error_min"]].to_numpy(float)).all()
          and pred[["predicted_eta_min","target_eta_min"]].gt(0).all().all()
          and np.allclose(pred.abs_error_min,np.abs(pred.predicted_eta_min-pred.target_eta_min),rtol=1e-9,atol=1e-10))
    rows=[]
    for p in ("period","global"):
        val=pd.read_csv(dev/f"12_validation_{p}.csv",low_memory=False)
        fit=pd.read_csv(dev/f"12_fit_{p}.csv",low_memory=False)
        for s in LABELS_14:
            v=val.loc[val.label_type.eq(s)].set_index("trip_id")
            g=pred.loc[pred.protocol.eq(p)&pred.label_type.eq(s)]
            if v.empty:
                check(p+"_"+s+"_no_invented_validation",g.empty)
                continue
            allowed=set(BASELINES_14)|{k for k,ss in POLICIES_14.items() if s in ss}
            check(p+"_"+s+"_all_models",set(g.model)==allowed)
            for name,d in g.groupby("model"):
                ok=set(d.trip_id)==set(v.index) and len(d)==len(v)
                if ok:
                    ref=v.loc[d.trip_id]
                    ok=(list(d.route_id)==list(ref.route_id) and
                        np.allclose(d.target_eta_min,ref.target_eta_min,rtol=1e-9,atol=1e-10))
                check(p+"_"+s+"_"+name+"_same_rows",ok)
                if name=="baseline_osrm":
                    expected_eta=ref.osrm_time_min
                elif name=="baseline_pooled_route_mean":
                    expected_eta=d.route_id.map(fit.groupby("route_id").target_eta_min.mean())
                elif name=="baseline_task_route_median":
                    expected_eta=d.route_id.map(fit.loc[fit.label_type.eq(s)].groupby("route_id").target_eta_min.median())
                else:
                    # Step 13 already performed reload and identical prediction checks.
                    # Do not train or use old test targets for selection.
                    expected_eta=None
                if expected_eta is not None:
                    check(p+"_"+s+"_"+name+"_baseline_recomputed",
                          np.allclose(d.predicted_eta_min,expected_eta,rtol=1e-9,atol=1e-10))
                mae=float(np.abs(d.predicted_eta_min-d.target_eta_min).mean())
                rows.append({"protocol":p,"label_type":s,"model":name,"samples":len(d),
                             "routes":d.route_id.nunique(),"mae_min":mae})
    calc=pd.DataFrame(rows)
    check("no_extra_prediction_groups",len(pred)==int(calc.samples.sum()))
    cols=["protocol","label_type","model","samples","routes","mae_min"]
    key=["protocol","label_type","model"]
    pd.testing.assert_frame_equal(calc[cols].sort_values(key).reset_index(drop=True),
                                  logged[cols].sort_values(key).reset_index(drop=True),
                                  check_dtype=False,rtol=1e-9,atol=1e-10)
    check("validation_mae_matches_step13",True)
    selection=[]
    for (p,s),g in calc.groupby(["protocol","label_type"]):
        rf=g[~g.model.isin(BASELINES_14)].sort_values(["mae_min","model"])
        baseline=g[g.model.isin(BASELINES_14)].sort_values(["mae_min","model"])
        win=rf.iloc[0]; b=baseline.iloc[0]; control=g[g.model.eq("pooled_control")].iloc[0]
        old=leader_log[(leader_log.protocol==p)&(leader_log.label_type==s)]
        check(p+"_"+s+"_leader_recomputed",len(old)==1 and old.iloc[0].best_rf==win.model
              and old.iloc[0].best_baseline==b.model and np.isclose(old.iloc[0].rf_mae_min,win.mae_min)
              and np.isclose(old.iloc[0].baseline_mae_min,b.mae_min))
        selection.append({"protocol":p,"label_type":s,"samples":int(win.samples),"routes":int(win.routes),
                          "winner":win.model,"mae_min":win.mae_min,"pooled_mae_min":control.mae_min,
                          "reduction_vs_pooled_pct":100*(control.mae_min-win.mae_min)/control.mae_min,
                          "best_baseline":b.model,"baseline_mae_min":b.mae_min,
                          "second_rf":rf.iloc[1].model,"margin_to_second_rf_min":rf.iloc[1].mae_min-win.mae_min,
                          "beats_baseline":bool(win.mae_min<b.mae_min)})
    selection=pd.DataFrame(selection)
    chosen={}
    for s in LABELS_14:
        d=selection[selection.label_type.eq(s)]
        expected_protocols={"period"} if s=="map_estimate" else {"period","global"}
        check(s+"_protocol_agreement",set(d.protocol)==expected_protocols and d.winner.nunique()==1
              and d.beats_baseline.all())
        winner=str(d.winner.iloc[0])
        # Only freeze the three unweighted policies agreed in step 13.
        # A changed winner requires review, not a silent new decision.
        check(s+"_agreed_unweighted_policy",winner==EXPECTED_WINNERS_14[s])
        chosen[s]=winner
    source_hashes={**hashes,**{f"13_retraining_validation/{r}":d for r,d in model_hashes.items()},
                   **{p.relative_to(output).as_posix():sha14(p) for p in input_files}}
    return selection,chosen,source_hashes,checks


def refit14(output,chosen,checks):
    """After policy selection, use all seen historical rows for future holdout ONLY."""
    output=Path(output)
    def check(name,ok):
        checks.append({"check":name,"status":"PASS" if bool(ok) else "FAIL"})
        if not ok:raise ValueError(name+" FAIL")
    archive_path=output/"06_model_features.csv"
    registry_path=output/"11_route_quality_review/11_route_registry.csv"
    data=pd.read_csv(archive_path,low_memory=False)
    train=pd.read_csv(output/"07_splits/07_train_period.csv",low_memory=False)
    test=pd.read_csv(output/"07_splits/07_test_period.csv",low_memory=False)
    # The OLD TEST is now historical training data, never evaluated after this refit.
    old_all=pd.concat([train,test],ignore_index=True)
    check("archive_unique_and_matches_old_split_ids",data.trip_id.is_unique and old_all.trip_id.is_unique
          and set(data.trip_id)==set(old_all.trip_id))
    pd.testing.assert_frame_equal(data.sort_values("trip_id").reset_index(drop=True),
                                  old_all.sort_values("trip_id").reset_index(drop=True),
                                  check_dtype=False,rtol=1e-9,atol=1e-10)
    check("archive_matches_old_split_values",True)
    data=data.sort_values(["departure_time_full","trip_id"],kind="stable").reset_index(drop=True)
    check("archive_features_targets_valid",not data[FEATURES_14+["target_eta_min","target_factor"]].isna().any().any()
          and np.isfinite(data[[c for c in FEATURES_14 if c!="route_id"]+["target_eta_min","target_factor"]].to_numpy(float)).all()
          and data[["osrm_distance_km","osrm_time_min","target_eta_min","target_factor"]].gt(0).all().all()
          and np.allclose(data.target_factor*data.osrm_time_min,data.target_eta_min,rtol=1e-8,atol=1e-8))
    check("archive_expected_labels",set(data.label_type)==set(LABELS_14))
    routes=pd.read_csv(registry_path,low_memory=False)
    refcols=["route_id","route_name","origin_lat","origin_lon","dest_lat","dest_lon",
             "osrm_distance_km","osrm_time_min","osrm_route_match_status","geometry_verified"]
    refs=routes[refcols].copy()
    check("reference_unique_covers_archive",refs.route_id.is_unique and set(refs.route_id)==set(data.route_id))
    joined=data.merge(refs[["route_id","osrm_distance_km","osrm_time_min"]],on="route_id",suffixes=("","_ref"),validate="many_to_one")
    check("frozen_reference_matches_history",all(np.allclose(joined[c],joined[c+"_ref"],rtol=1e-9,atol=1e-10)
          for c in ("osrm_distance_km","osrm_time_min")))
    models={};fit_rows=[]
    for name in ["pooled_control",*dict.fromkeys(chosen.values())]:
        fit=data[data.label_type.isin(POLICIES_14[name])]
        pipeline=pipeline14()
        pipeline.fit(fit[FEATURES_14],fit.target_factor,rf__sample_weight=np.ones(len(fit)))
        check(name+"_fit_features_routes",list(pipeline.feature_names_in_)==FEATURES_14 and
              set(pipeline.named_steps["preprocess"].named_transformers_["route"].categories_[0])==set(fit.route_id))
        models[name]=pipeline
        fit_rows.append({"model":name,"fit_rows":len(fit),"fit_routes":fit.route_id.nunique(),
                         "training_label_types":";".join(POLICIES_14[name]),"status":"FROZEN_CANDIDATE_NOT_DEPLOYED"})
    baselines={"pooled_route_mean":data.groupby("route_id").target_eta_min.mean().to_dict(),
               "task_route_median":{s:data[data.label_type.eq(s)].groupby("route_id").target_eta_min.median().to_dict()
                                    for s in LABELS_14}}
    supported={s:sorted(data.loc[data.label_type.eq(s),"route_id"].unique(),key=lambda x:int(x[1:])) for s in LABELS_14}
    check("scope_estimate_13_api_3",len(supported["map_estimate"])==13 and
          supported["map_api_forecast"]==supported["map_api_live"]==["R1","R2","R3"])
    archive_hashes={p.relative_to(output).as_posix():sha14(p) for p in (archive_path,registry_path)}
    return data,refs,models,baselines,pd.DataFrame(fit_rows),supported,archive_hashes


def print14(selection,fit_summary,checks,supported):
    print("===== 14. MODEL SELECTION & FREEZE =====")
    print("Select by development validation only; old test is now historical fit data.")
    print("\n===== SELECTION EVIDENCE (minutes) =====")
    print(selection.round(4).to_string(index=False))
    print("\n===== FROZEN LABEL TASKS =====")
    for s,name in EXPECTED_WINNERS_14.items():
        print(s,"->",name,"| routes:",", ".join(supported[s]))
    print("\n===== FULL HISTORICAL REFIT (NO NEW MAE) =====")
    print(fit_summary.to_string(index=False))
    c=pd.DataFrame(checks)
    print("\nChecks:",int(c.status.eq("PASS").sum()),"PASS |",int(c.status.eq("FAIL").sum()),"FAIL")
    print("Frozen models are candidates for NEW prospective holdout, not deployment.")
    print("No old-test scoring; no actual-vehicle accuracy claim; no website model overwrite.")


HOLDOUT_COLUMNS_14=["trip_id","route_id","label_type","departure_time_full","collected_at_utc",
                    "target_eta_min","travel_mode","route_geometry_evidence","raw_evidence_ref"]


if __name__=="__main__":
    root=Path(__file__).resolve().parents[1]
    output=root/"ml_workshop"/"output"
    out=output/"14_model_selection"
    # Do not silently move the freeze date by rerunning after new labels are collected.
    if (out/"14_frozen_manifest.json").exists():
        raise FileExistsError("Frozen manifest already exists. Preserve this experiment; use a new version folder if intentionally refitting.")
    selection,chosen,hashes,checks=select14(output)
    data,refs,models,baselines,fit_summary,supported,archive_hashes=refit14(output,chosen,checks)
    hashes.update(archive_hashes)
    out.mkdir(parents=True,exist_ok=True)
    model_dir=out/"frozen_models"
    model_dir.mkdir(exist_ok=True)
    model_hashes={}
    for name,model in models.items():
        path=model_dir/f"{name}.joblib"
        joblib.dump(model,path)
        loaded=joblib.load(path)
        probe=data[data.label_type.isin(POLICIES_14[name])][FEATURES_14].head(16)
        if not np.allclose(loaded.predict(probe),model.predict(probe),rtol=1e-10,atol=1e-10):
            raise ValueError("Reload mismatch: "+name)
        model_hashes[path.relative_to(out).as_posix()]=sha14(path)
        checks.append({"check":name+"_artifact_reload","status":"PASS"})
    if not all(sha14(output/rel)==digest for rel,digest in hashes.items()):
        raise ValueError("Historical inputs changed")
    checks.append({"check":"historical_inputs_unchanged","status":"PASS"})
    selection.to_csv(out/"14_selection_evidence.csv",index=False,encoding="utf-8-sig")
    fit_summary.to_csv(out/"14_refit_summary.csv",index=False,encoding="utf-8-sig")
    pd.DataFrame(checks).to_csv(out/"14_selection_checks.csv",index=False,encoding="utf-8-sig")
    refs.to_csv(out/"14_frozen_route_reference.csv",index=False,encoding="utf-8-sig")
    data[["trip_id","route_id","label_type","departure_time_full"]].to_csv(out/"14_historical_membership.csv",index=False,encoding="utf-8-sig")
    (out/"14_baselines.json").write_text(json.dumps(baselines,ensure_ascii=False,indent=2),encoding="utf-8")
    template=out/"14_new_holdout_template.csv"
    if not template.exists():
        pd.DataFrame(columns=HOLDOUT_COLUMNS_14).to_csv(template,index=False,encoding="utf-8-sig")
    frozen=datetime.now(timezone.utc).isoformat()
    manifest={
        "stage":"FROZEN_PENDING_NEW_HOLDOUT","frozen_at_utc":frozen,
        "latest_historical_departure_local":str(pd.to_datetime(data.departure_time_full,format="mixed").max()),
        "historical_rows":len(data),"historical_scope":"all previously seen 06 data, including old test; no score on historical data",
        "tasks":{s:{"model":chosen[s],"artifact":f"frozen_models/{chosen[s]}.joblib",
                    "supported_routes":supported[s]} for s in LABELS_14},
        "control_artifact":"frozen_models/pooled_control.joblib","features":FEATURES_14,"target":"target_factor",
        "rf_params":PARAMS_14,"eta_reconstruction":"factor_prediction * osrm_time_min",
        "time_zone":"Asia/Ho_Chi_Minh","time_rules":{"weekday":"Monday=0","peak_hours":"07..09 and 15..19","hour":"integer 0..23"},
        "scope":"Map proxy tasks only. Explicit task selection before label observation. No actual-vehicle label model or automatic fallback.",
        "holdout_rule":"New unique trip IDs, departures and label collection after frozen_at_utc and after historical period; same fixed routes/geometry/transport mode and matching label collection process. Record evidence. Forecast lead 6-13 days as historical; Live at departure; estimate at time of departure. Do not mix measured vehicle labels with proxies.",
        "collection_goal":"At least 7 distinct local days including weekdays and weekend; at least 28 samples per supported route per task, covering peak and off-peak. Report insufficient coverage rather than dropping difficult rows.",
        "evaluation_rule":"Compare frozen task model, pooled RF, OSRM and task median on exactly the same eligible new rows. Unweighted MAE minutes by task, route and overall only where justified. No tuning after viewing holdout.",
        "geometry_status":"Reference geometry still unverified; verify same intended route and retain evidence, not silent changes to feature definition.",
        "holdout_template_columns":HOLDOUT_COLUMNS_14,"model_sha256":model_hashes,
        "frozen_auxiliary_sha256":{name:sha14(out/name) for name in (
            "14_selection_evidence.csv","14_refit_summary.csv","14_selection_checks.csv",
            "14_frozen_route_reference.csv","14_historical_membership.csv","14_baselines.json")},
        "input_sha256":hashes,"input_unchanged":True,"future_holdout_evaluated":False,
        "python":platform.python_version(),"sklearn":sklearn.__version__,"pandas":pd.__version__,
        "script_sha256":sha14(__file__)}
    (out/"14_frozen_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    print14(selection,fit_summary,checks,supported)
    print("Frozen at UTC:",frozen)
    print("New holdout template:",template)
    print("Da xuat:",out/"14_frozen_manifest.json")
    print("Frozen models:",model_dir)
