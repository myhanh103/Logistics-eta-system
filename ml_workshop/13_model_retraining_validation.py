"""Step 13: controlled RF data-policy experiments on inner validation, not old test."""
from pathlib import Path
import hashlib
import importlib.util
import json
import platform
import time
import numpy as np
import pandas as pd
import joblib
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

PROTOCOLS_13 = ("period", "global")
LABELS_13 = ("map_estimate", "map_api_forecast", "map_api_live")
FEATURES_13 = ["route_id","osrm_distance_km","osrm_time_min","hour",
               "day_of_week","is_peak","is_weekend"]
RF_PARAMS_13 = dict(n_estimators=200,max_depth=12,min_samples_leaf=5,
                    max_features=1.0,random_state=42,n_jobs=2)
BASELINES_13 = ("baseline_osrm","baseline_pooled_route_mean","baseline_task_route_median")
CANDIDATES_13 = {
    "pooled_control": LABELS_13,
    "qc_weighted": LABELS_13,
    "source_balanced": LABELS_13,
    "estimate_only": ("map_estimate",),
    "api_only": ("map_api_forecast","map_api_live"),
    "forecast_only": ("map_api_forecast",),
    "live_only": ("map_api_live",),
}


def sha13(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_inputs13(root, prepare12, flag_cols):
    """Recompute step-12 plans from old train and verify all saved inputs.
    Old test files are hashed for integrity only; their CSVs/labels are never loaded.
    """
    output=Path(root)/"ml_workshop"/"output"
    dev=output/"12_data_quality_improvement"
    split=output/"07_splits"
    qc=output/"11_route_quality_review"
    manifest=json.loads((dev/"12_candidate_manifest.json").read_text(encoding="utf-8"))
    schema=json.loads((output/"06_feature_schema.json").read_text(encoding="utf-8"))
    if not manifest.get("inputs_unchanged") or manifest["stage"]!="development_only":
        raise ValueError("Step 12 manifest is not a development-only result")
    required_hashes={"06_feature_schema.json","07_splits/07_split_membership.csv",
                     "07_splits/07_split_checks.csv","11_route_quality_review/11_row_quality_flags.csv",
                     "11_route_quality_review/11_quality_checks.csv",
                     *[f"07_splits/07_{s}_{p}.csv" for p in PROTOCOLS_13 for s in ("train","test")]}
    # Step 12 used str(Path.relative_to(...)): Windows writes backslashes,
    # while POSIX writes forward slashes. Normalize only path keys; keep hashes.
    raw_hashes=manifest["input_sha256"]
    normalized_hashes={key.replace("\\", "/"):digest for key,digest in raw_hashes.items()}
    if len(normalized_hashes)!=len(raw_hashes):
        raise ValueError("Duplicate normalized paths in step 12 manifest")
    missing=required_hashes-set(normalized_hashes)
    unexpected=set(normalized_hashes)-required_hashes
    if missing or unexpected:
        raise ValueError(f"Step 12 input manifest mismatch: missing={sorted(missing)}, unexpected={sorted(unexpected)}")
    for rel,digest in normalized_hashes.items():
        if sha13(output/rel)!=digest:
            raise ValueError("Input changed since step 12: "+rel+"; rerun/check step 12")
    old_train={p:pd.read_csv(split/f"07_train_{p}.csv",low_memory=False) for p in PROTOCOLS_13}
    membership=pd.read_csv(split/"07_split_membership.csv",low_memory=False)
    flags=pd.read_csv(qc/"11_row_quality_flags.csv",usecols=flag_cols,low_memory=False)
    expected, expected_manifest=prepare12(old_train,membership,flags,schema)
    for name in ("feature_schema","candidates","inner_cutoffs","qc_weight_rule","source_weight_rule","validation_fraction_per_available_label","bucket_minutes"):
        if manifest[name]!=expected_manifest[name]:
            raise ValueError("Manifest mismatch: "+name)
    tables={}
    paths=[output/rel for rel in sorted(required_hashes)]
    paths.append(dev/"12_candidate_manifest.json")
    for name,table in expected.items():
        path=dev/name
        actual=pd.read_csv(path,low_memory=False)
        try:
            pd.testing.assert_frame_equal(actual.fillna("") if name=="12_quality_checks.csv" else actual,
                                          table.reset_index(drop=True).fillna("") if name=="12_quality_checks.csv" else table.reset_index(drop=True),
                                          check_dtype=False,rtol=1e-9,atol=1e-10)
        except AssertionError as exc:
            raise ValueError("Step 12 saved CSV differs from recomputed plan: "+name) from exc
        tables[name]=actual
        paths.append(path)
    if tables["12_quality_checks.csv"].status.eq("FAIL").any():
        raise ValueError("Step 12 contains FAIL")
    hashes={p.relative_to(output).as_posix():sha13(p) for p in paths}
    return tables,manifest,schema,hashes


def rf_pipeline13():
    prep=ColumnTransformer([
        ("route",OneHotEncoder(handle_unknown="ignore"),["route_id"]),
        ("num","passthrough",[c for c in FEATURES_13 if c!="route_id"]),
    ],remainder="drop")
    return Pipeline([("preprocess",prep),("rf",RandomForestRegressor(**RF_PARAMS_13))])


def metrics13(group):
    error=group.predicted_eta_min.to_numpy(float)-group.target_eta_min.to_numpy(float)
    ae=np.abs(error)
    return {"samples":len(group),"routes":group.route_id.nunique(),
            "mae_min":float(ae.mean()),"rmse_min":float(np.sqrt(np.mean(error**2))),
            "bias_min":float(error.mean()),"p90_ae_min":float(np.quantile(ae,.9)),
            "within_5_pct":float((ae<=5).mean()*100)}


def experiment13(tables, manifest, schema):
    """Fit once per data policy and protocol; evaluate exactly the applicable label tasks."""
    checks,fit_log,predictions,baselines=[],[],[],{}
    models={}
    def check(p,name,ok,detail=""):
        checks.append({"protocol":p,"check":name,"status":"PASS" if bool(ok) else "FAIL","detail":detail})
        if not ok:
            raise ValueError(p+": "+name+" FAIL | "+detail)
    check("all","feature_allowlist_exact",FEATURES_13==schema["baseline_features"]
          and not(set(FEATURES_13)&set(schema["metadata_columns"]+schema["target_columns"]+["sample_weight"])))
    check("all","candidate_scope_exact",manifest["candidates"]=={k:list(v) for k,v in CANDIDATES_13.items()})
    weights=tables["12_candidate_fit_weights.csv"]
    members=tables["12_dev_membership.csv"]
    check("all","candidate_weight_keys_unique",not weights.duplicated(["protocol","candidate","trip_id"]).any())
    for p in PROTOCOLS_13:
        fit=tables[f"12_fit_{p}.csv"].copy()
        val=tables[f"12_validation_{p}.csv"].copy()
        mem=members[members.protocol.eq(p)]
        fit_ids,val_ids=set(fit.trip_id),set(val.trip_id)
        check(p,"dev_fit_validation_ids_exact",fit.trip_id.is_unique and val.trip_id.is_unique
              and fit_ids==set(mem.loc[mem.subset.eq("fit"),"trip_id"])
              and val_ids==set(mem.loc[mem.subset.eq("validation"),"trip_id"]) and not(fit_ids&val_ids))
        check(p,"valid_features_and_targets",all(
            not d[FEATURES_13+["target_eta_min","target_factor"]].isna().any().any()
            and np.isfinite(d[[c for c in FEATURES_13 if c!="route_id"]+["target_eta_min","target_factor"]].to_numpy(float)).all()
            and (d[["osrm_time_min","osrm_distance_km","target_eta_min","target_factor"]]>0).all().all()
            and np.allclose(d.target_eta_min,d.target_factor*d.osrm_time_min,rtol=1e-8,atol=1e-8)
            for d in (fit,val)))
        check(p,"protocol_weights_only_fit",set(weights.loc[weights.protocol.eq(p),"trip_id"]).issubset(fit_ids))
        vlabels=[s for s in LABELS_13 if val.label_type.eq(s).any()]
        means=fit.groupby("route_id").target_eta_min.mean()
        task_medians={s:fit.loc[fit.label_type.eq(s)].groupby("route_id").target_eta_min.median()
                      for s in vlabels}
        baselines[p]={"pooled_route_mean":{str(k):float(v) for k,v in means.items()},
                      "task_route_median":{s:{str(k):float(v) for k,v in m.items()} for s,m in task_medians.items()}}
        def record(name,d,eta,fit_rows):
            eta=np.asarray(eta,float)
            check(p,name+"_"+str(d.label_type.iloc[0])+"_positive_predictions",
                  len(d)==len(eta) and len(d)>0 and np.isfinite(eta).all() and (eta>0).all())
            q=d[["trip_id","route_id","label_type","departure_time_full","target_eta_min"]].copy()
            q.insert(0,"model",name)
            q.insert(0,"protocol",p)
            q["predicted_eta_min"]=eta
            q["abs_error_min"]=np.abs(eta-q.target_eta_min.to_numpy(float))
            q["fit_rows"]=fit_rows
            predictions.append(q)

        for s in vlabels:
            d=val.loc[val.label_type.eq(s)]
            record("baseline_osrm",d,d.osrm_time_min,0)
            record("baseline_pooled_route_mean",d,d.route_id.map(means),len(fit))
            record("baseline_task_route_median",d,d.route_id.map(task_medians[s]),int(fit.label_type.eq(s).sum()))

        for name,labels in CANDIDATES_13.items():
            w=weights.loc[weights.protocol.eq(p)&weights.candidate.eq(name)].set_index("trip_id")
            available=fit.loc[fit.label_type.isin(labels)].copy()
            check(p,name+"_fit_scope_exact",len(available)>0 and set(w.index)==set(available.trip_id)
                  and not(w.index.has_duplicates))
            sample_weight=w.loc[available.trip_id,"sample_weight"].to_numpy(float)
            check(p,name+"_positive_fit_weights",np.isfinite(sample_weight).all() and (sample_weight>0).all()
                  and w.loc[available.trip_id,"route_id"].tolist()==available.route_id.tolist()
                  and w.loc[available.trip_id,"label_type"].tolist()==available.label_type.tolist())
            eligible=[s for s in vlabels if s in labels]
            if not eligible:
                fit_log.append({"protocol":p,"model":name,"fit_rows":len(available),
                                "fit_routes":available.route_id.nunique(),"weight_sum":float(sample_weight.sum()),
                                "encoded_features":np.nan,"fit_seconds":0.0,"status":"SKIPPED_NO_VALIDATION"})
                continue
            pipeline=rf_pipeline13()
            start=time.perf_counter()
            # Only DEV FIT data and weights enter .fit; no source/QC feature.
            pipeline.fit(available[FEATURES_13],available.target_factor,rf__sample_weight=sample_weight)
            elapsed=time.perf_counter()-start
            prep=pipeline.named_steps["preprocess"]
            cats=prep.named_transformers_["route"].categories_[0]
            check(p,name+"_encoder_train_only",set(map(str,cats))==set(available.route_id.astype(str)))
            check(p,name+"_input_allowlist",list(pipeline.feature_names_in_)==FEATURES_13
                  and pipeline.named_steps["rf"].get_params()["random_state"]==RF_PARAMS_13["random_state"])
            models[(p,name)]=pipeline
            fit_log.append({"protocol":p,"model":name,"fit_rows":len(available),
                            "fit_routes":available.route_id.nunique(),"weight_sum":float(sample_weight.sum()),
                            "encoded_features":len(prep.get_feature_names_out()),
                            "fit_seconds":elapsed,"status":"FITTED_DEV_ONLY"})
            for s in eligible:
                d=val.loc[val.label_type.eq(s)]
                check(p,name+"_"+s+"_validation_routes_known",set(d.route_id).issubset(set(available.route_id)))
                eta=pipeline.predict(d[FEATURES_13])*d.osrm_time_min.to_numpy(float)
                record(name,d,eta,len(available))

    preds=pd.concat(predictions,ignore_index=True)
    check("all","unique_prediction_keys",not preds.duplicated(["protocol","model","trip_id"]).any())
    grouped=[]
    for (p,s,name),g in preds.groupby(["protocol","label_type","model"],sort=False):
        expected=tables[f"12_validation_{p}.csv"]
        expected=expected[expected.label_type.eq(s)]
        check(p,name+"_"+s+"_same_validation_ids",set(g.trip_id)==set(expected.trip_id))
        # Check both identity and target, not merely same count.
        y=expected.set_index("trip_id").loc[g.trip_id,"target_eta_min"].to_numpy(float)
        check(p,name+"_"+s+"_same_validation_targets",np.allclose(g.target_eta_min,y,rtol=1e-10,atol=1e-10))
        grouped.append({"protocol":p,"label_type":s,"model":name,
                        "model_kind":"baseline" if name in BASELINES_13 else "random_forest",**metrics13(g)})
    metrics=pd.DataFrame(grouped)
    route_metrics=pd.DataFrame([{"protocol":p,"label_type":s,"model":m,"route_id":r,**metrics13(g)}
                                for (p,s,m,r),g in preds.groupby(["protocol","label_type","model","route_id"])])
    comparisons=[]
    for (p,s),g in metrics.groupby(["protocol","label_type"],sort=False):
        control=float(g.loc[g.model.eq("pooled_control"),"mae_min"].iloc[0])
        base=g[g.model_kind.eq("baseline")].sort_values(["mae_min","model"]).iloc[0]
        for _,r in g[g.model_kind.eq("random_forest")].iterrows():
            comparisons.append({"protocol":p,"label_type":s,"candidate":r.model,"samples":int(r.samples),
                                "mae_min":r.mae_min,"pooled_rf_mae_min":control,
                                "reduction_vs_pooled_min":control-r.mae_min,
                                "reduction_vs_pooled_pct":100*(control-r.mae_min)/control if control>0 else np.nan,
                                "best_baseline":base.model,"best_baseline_mae_min":base.mae_min,
                                "reduction_vs_best_baseline_min":base.mae_min-r.mae_min})
    compare=pd.DataFrame(comparisons)
    leaders=[]
    for (p,s),g in metrics.groupby(["protocol","label_type"],sort=False):
        rf=g[g.model_kind.eq("random_forest")].sort_values(["mae_min","model"]).iloc[0]
        base=g[g.model_kind.eq("baseline")].sort_values(["mae_min","model"]).iloc[0]
        leaders.append({"protocol":p,"label_type":s,"samples":int(rf.samples),"routes":int(rf.routes),
                        "best_rf":rf.model,"rf_mae_min":rf.mae_min,"best_baseline":base.model,
                        "baseline_mae_min":base.mae_min,"rf_minus_baseline_min":rf.mae_min-base.mae_min,
                        "validation_leader":rf.model if rf.mae_min<base.mae_min else base.model,
                        "status":"DEVELOPMENT_ONLY_NOT_FINAL"})
    leader=pd.DataFrame(leaders)
    # Overall MAE only for models that predict EVERY validation row in the protocol.
    overall=[]
    for (p,m),g in preds.groupby(["protocol","model"]):
        val=tables[f"12_validation_{p}.csv"]
        if set(g.trip_id)==set(val.trip_id):
            overall.append({"protocol":p,"model":m,**metrics13(g)})
    overall=pd.DataFrame(overall)
    check("all","no_missing_or_extra_task_models",all(
        set(g.model)==set(BASELINES_13)|{name for name,ss in CANDIDATES_13.items() if s in ss}
        for (p,s),g in metrics.groupby(["protocol","label_type"])))
    report={"13_validation_by_source.csv":metrics,"13_validation_by_route.csv":route_metrics,
            "13_comparisons.csv":compare,"13_validation_leaders.csv":leader,
            "13_full_validation_metrics.csv":overall,"13_validation_predictions.csv":preds,
            "13_fit_summary.csv":pd.DataFrame(fit_log),"13_validation_checks.csv":pd.DataFrame(checks)}
    return report,models,baselines


def print13(report):
    print("===== 13. MODEL RETRAINING & VALIDATION =====")
    print("RF: basic 7 features, target_factor; same parameters, dev fit only.")
    print("Validation MAE (minutes) = mean absolute error vs MAP PROXY, not vehicle measurements.")
    cols=["label_type","model","samples","mae_min","rmse_min","bias_min","p90_ae_min","within_5_pct"]
    for p in PROTOCOLS_13:
        print("\n===== VALIDATION",p.upper(),"BY LABEL =====")
        d=report["13_validation_by_source.csv"]
        q=d[d.protocol.eq(p)][cols].round(4)
        print(q.to_string(index=False))
    print("\n===== FULL VALIDATION (only complete-coverage models) =====")
    print(report["13_full_validation_metrics.csv"].round(4).to_string(index=False))
    print("\n===== CONTROLLED DATA EFFECT (positive = less MAE) =====")
    q=report["13_comparisons.csv"]
    print(q[["protocol","label_type","candidate","mae_min","reduction_vs_pooled_min",
             "reduction_vs_pooled_pct","reduction_vs_best_baseline_min"]].round(4).to_string(index=False))
    print("\n===== DEVELOPMENT LEADERS (not independent final results) =====")
    print(report["13_validation_leaders.csv"].round(4).to_string(index=False))
    print("\n===== FIT =====")
    print(report["13_fit_summary.csv"].round(3).to_string(index=False))
    c=report["13_validation_checks.csv"]
    print("\nChecks:",int(c.status.eq("PASS").sum()),"PASS |",int(c.status.eq("FAIL").sum()),"FAIL")
    print("Global has no estimate validation. Source-only models do not cover other tasks.")
    print("No old test predictions, no parameter search, no website model overwrite.")
    print("Validation leaders are exploratory; require a new untouched later holdout.")


def plot13(report):
    metrics=report["13_validation_by_source.csv"]
    fig,axes=plt.subplots(2,3,figsize=(15,8.4),sharex=False)
    for i,p in enumerate(PROTOCOLS_13):
        for j,s in enumerate(LABELS_13):
            ax=axes[i,j]
            d=metrics[(metrics.protocol==p)&(metrics.label_type==s)]
            title=s.replace("map_api_","").replace("map_","").title()
            if d.empty:
                ax.axis("off")
                ax.text(.5,.5,f"{p.title()} / {title}\nNo validation samples",ha="center",va="center",fontsize=12)
                continue
            d=d.sort_values("mae_min",ascending=False)
            labels=d.model.str.replace("baseline_","",regex=False).str.replace("_"," ",regex=False)
            colors=np.where(d.model_kind.eq("baseline"),"#64748b","#2563eb")
            ax.barh(labels,d.mae_min,color=colors)
            ax.set_title(f"{p.title()} / {title} (n={d.samples.iloc[0]})",fontsize=11)
            ax.set_xlabel("MAE (minutes)")
            ax.grid(axis="x",alpha=.22)
            ax.set_xlim(0,max(d.mae_min.max(),.1)*1.20)
            for y,mae in enumerate(d.mae_min):
                ax.text(mae+max(d.mae_min.max(),.1)*.025,y,f"{mae:.2f}",va="center",fontsize=9)
    fig.suptitle("Inner validation by label — same rows within each panel; grey = baselines",fontsize=15)
    fig.tight_layout(rect=[0,0,1,.96],w_pad=2.2,h_pad=2.0)
    return fig


if __name__=="__main__":
    root=Path(__file__).resolve().parents[1]
    output=root/"ml_workshop"/"output"
    out=output/"13_retraining_validation"
    # Use the same audited step-12 implementation to verify exact weights and cohorts.
    prior=Path(__file__).with_name("12_data_quality_improvement.py")
    spec=importlib.util.spec_from_file_location("step12_data_policy",prior)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tables,manifest,schema,hashes=load_inputs13(root,module.prepare_candidates12,module.FLAG_COLS_12)
    report,models,baselines=experiment13(tables,manifest,schema)
    out.mkdir(parents=True,exist_ok=True)
    model_dir=out/"dev_models"
    model_dir.mkdir(exist_ok=True)
    checks=report["13_validation_checks.csv"]
    reload_rows=[]
    model_files={}
    for (p,name),pipeline in models.items():
        path=model_dir/f"{p}__{name}.joblib"
        joblib.dump(pipeline,path)
        loaded=joblib.load(path)
        frame=tables[f"12_validation_{p}.csv"]
        # Compare reload predictions only on validation rows applicable to the model.
        probe=frame[frame.label_type.isin(CANDIDATES_13[name])][FEATURES_13].head(16)
        if not np.allclose(loaded.predict(probe),pipeline.predict(probe),rtol=1e-10,atol=1e-10):
            raise ValueError("Model reload differs: "+name)
        reload_rows.append({"protocol":p,"check":name+"_artifact_reload","status":"PASS","detail":""})
        model_files[path.relative_to(out).as_posix()]=sha13(path)
    if hashes!={name:sha13(output/name) for name in hashes}:
        raise ValueError("Input changed during step 13")
    reload_rows.append({"protocol":"all","check":"input_hashes_unchanged","status":"PASS","detail":"Old test bytes hashed only"})
    report["13_validation_checks.csv"]=pd.concat([checks,pd.DataFrame(reload_rows)],ignore_index=True)
    for name,df in report.items():
        df.to_csv(out/name,index=False,encoding="utf-8-sig")
    (out/"13_baseline_definitions.json").write_text(json.dumps(baselines,indent=2),encoding="utf-8")
    fig=plot13(report)
    fig.savefig(out/"13_validation_mae_by_source.png",dpi=150,bbox_inches="tight")
    plt.close(fig)
    run={
        "stage":"development_only","features":FEATURES_13,"target":"target_factor",
        "eta_reconstruction":"factor_prediction * osrm_time_min","rf_params":RF_PARAMS_13,
        "candidates":manifest["candidates"],"inner_cutoffs":manifest["inner_cutoffs"],
        "protocol_rule":"report period and global separately",
        "task_rule":"evaluate each label task with identical validation IDs; no automatic oracle routing from observed target label",
        "model_artifacts":"development models only, not production",
        "old_test":"not read as a CSV; SHA-256 verified only; previous step 09 results are historical",
        "limitations":"All labels are map proxies; global validation has only 3 routes and 2 label types; period not global chronology; validation model ranking is exploratory",
        "python":platform.python_version(),"sklearn":sklearn.__version__,"pandas":pd.__version__,
        "source_step12_script_sha256":sha13(prior),"source_step13_script_sha256":sha13(__file__),
        "input_sha256":hashes,"input_unchanged":True,"model_sha256":model_files}
    (out/"13_retraining_manifest.json").write_text(json.dumps(run,ensure_ascii=False,indent=2),encoding="utf-8")
    print13(report)
    print("Reload verified",len(model_files),"dev-only RF pipelines.")
    print("SHA256 input/test: KHONG THAY DOI.")
    for name in [*report,"13_baseline_definitions.json","13_validation_mae_by_source.png","13_retraining_manifest.json"]:
        print("Da xuat:",out/name)
    print("DEV models:",model_dir)
