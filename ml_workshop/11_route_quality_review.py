"""Step 11: route-quality and API provenance review. No source/model edits."""
from pathlib import Path
import hashlib
import json
from datetime import timezone, timedelta
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

INPUTS_11 = ["03_trips_cleaned.csv","04_qc_review.csv","06_model_features.csv",
             "10_label_source_audit/10_forecast_live_pairs.csv"]
RAW_11 = {"map_api_forecast":"data/raw/tomtom/tomtom_raw.csv",
          "map_api_live":"data/raw/tomtom/tomtom_live_raw.csv"}
VN_TZ=timezone(timedelta(hours=7))


def hash11(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def route_order(series):
    return series.astype(str).str.extract(r"(\d+)",expand=False).astype(int)


def trace_raw11(d, project_root):
    """Match raw OK rows to merged rows by route and exact local departure."""
    details, summaries, extras = [], [], []
    for label, rel in RAW_11.items():
        target=d[d.label_type.eq(label)][["trip_id","route_id","departure_time_full","actual_travel_time",
                                         "distance_km","travel_mode"]].copy()
        file=project_root/rel
        if not file.exists():
            summaries.append({"label_type":label,"status":"RAW_MISSING","merged_rows":len(target)})
            continue
        raw=pd.read_csv(file,low_memory=False)
        required={"route_id","depart_at","status","length_m","travel_time_s","travel_mode","fetched_at"}
        if not required.issubset(raw.columns):
            summaries.append({"label_type":label,"status":"RAW_SCHEMA_MISSING","merged_rows":len(target)})
            continue
        okay=raw[raw.status.eq("ok")].copy()
        ok_rows=len(okay)
        # Mirror collector: keep last OK entry per route + original depart_at.
        okay=okay.drop_duplicates(["route_id","depart_at"],keep="last")
        dt=pd.to_datetime(okay.depart_at,format="mixed",utc=True,errors="coerce")
        ft=pd.to_datetime(okay.fetched_at,format="mixed",utc=True,errors="coerce")
        explicit_dep=okay.depart_at.astype("string").str.contains(r"(?:Z|[+-]\d\d:\d\d)$",regex=True,na=False)
        explicit_fetch=okay.fetched_at.astype("string").str.contains(r"(?:Z|[+-]\d\d:\d\d)$",regex=True,na=False)
        okay["raw_ts_local"]=dt.dt.tz_convert(VN_TZ).dt.tz_localize(None).where(explicit_dep)
        okay["raw_fetched_at"]=okay.fetched_at
        okay["lead_hours"]=(dt-ft).dt.total_seconds().div(3600).where(explicit_dep&explicit_fetch)
        okay["raw_eta_min"]=(pd.to_numeric(okay.travel_time_s,errors="coerce")/60).round(1)
        okay["raw_distance_km"]=(pd.to_numeric(okay.length_m,errors="coerce")/1000).round(2)
        okay=okay.rename(columns={"travel_mode":"raw_travel_mode"})
        valid=okay[okay.raw_ts_local.notna()].copy()
        if valid.duplicated(["route_id","raw_ts_local"]).any():
            summaries.append({"label_type":label,"status":"AMBIGUOUS_RAW_KEYS","merged_rows":len(target),
                              "raw_rows":len(raw),"raw_ok":ok_rows,"raw_error":len(raw)-ok_rows})
            continue
        target["raw_ts_local"]=pd.to_datetime(target.departure_time_full,format="mixed",errors="raise")
        cols=["route_id","raw_ts_local","raw_fetched_at","lead_hours","raw_eta_min","raw_distance_km","raw_travel_mode"]
        joined=target.merge(valid[cols],on=["route_id","raw_ts_local"],how="outer",indicator=True,validate="one_to_one")
        e=joined[joined._merge.eq("right_only")].copy()
        e["label_type"]=label
        extras.append(e[["label_type","route_id","raw_ts_local","raw_fetched_at","raw_eta_min","raw_distance_km","lead_hours"]])
        j=joined[joined._merge.ne("right_only")].copy()
        j["label_type"]=label
        j["raw_matched"]=j._merge.eq("both")
        j["eta_equal"]=j.raw_matched & np.isclose(j.actual_travel_time,j.raw_eta_min,rtol=0,atol=1e-6)
        j["distance_equal"]=j.raw_matched & np.isclose(j.distance_km,j.raw_distance_km,rtol=0,atol=1e-6)
        j["mode_equal"]=j.raw_matched & j.travel_mode.eq(j.raw_travel_mode)
        j["trace_time_available"]=j.lead_hours.notna() & j.raw_matched
        # A positive lead is time from response fetch to scheduled departure, not measured travel.
        good=j[j.trace_time_available]
        summaries.append({"label_type":label,"status":"COMPARED","merged_rows":len(target),
                          "raw_rows":len(raw),"raw_ok":ok_rows,"raw_error":len(raw)-ok_rows,
                          "ok_unique":len(okay),"raw_missing_departure":int(okay.raw_ts_local.isna().sum()),
                          "matched":int(j.raw_matched.sum()),"unmatched_merged":int((~j.raw_matched).sum()),
                          "extra_raw_ok":len(e),"eta_equal":int(j.eta_equal.sum()),
                          "distance_equal":int(j.distance_equal.sum()),"mode_equal":int(j.mode_equal.sum()),
                          "time_available":int(j.trace_time_available.sum()),
                          "lead_min_hours":good.lead_hours.min(),"lead_median_hours":good.lead_hours.median(),
                          "lead_max_hours":good.lead_hours.max()})
        details.append(j.drop(columns="_merge"))
    trace=pd.concat(details,ignore_index=True) if details else pd.DataFrame(columns=["trip_id","label_type","raw_matched","eta_equal","distance_equal","mode_equal","trace_time_available","lead_hours"])
    extra=pd.concat(extras,ignore_index=True) if extras else pd.DataFrame(columns=["label_type","route_id","raw_ts_local","raw_fetched_at","raw_eta_min","raw_distance_km","lead_hours"])
    return trace,pd.DataFrame(summaries),extra


def route_review11(clean, old_review, features, pairs, project_root):
    d=clean.copy().reset_index(drop=True)
    checks=[]
    def check(name,ok,note=""):
        checks.append({"check":name,"status":"PASS" if bool(ok) else "FAIL","note":note})
        if not ok: raise ValueError(f"{name}: FAIL")
    def warning(name,n,note):
        if n:checks.append({"check":name,"status":"WARN","note":f"{n} | {note}"})
    check("unique_ids",all(x.trip_id.is_unique and x.trip_id.notna().all() for x in [d,old_review,features]))
    check("clean_feature_id_set",set(d.trip_id)==set(features.trip_id))
    check("old_review_subset",set(old_review.trip_id).issubset(set(d.trip_id)))
    f=features.set_index("trip_id").loc[d.trip_id]
    check("old_review_matches_feature_flag",set(old_review.trip_id)==set(features.loc[features.needs_review.eq(1),"trip_id"]))
    check("feature_identity_and_target",np.array_equal(d.route_id.to_numpy(),f.route_id.to_numpy())
          and np.array_equal(d.label_type.to_numpy(),f.label_type.to_numpy())
          and np.allclose(d.actual_travel_time,f.target_eta_min)
          and np.allclose(d.osrm_distance_km,f.osrm_distance_km)
          and np.allclose(d.osrm_time_min,f.osrm_time_min))
    num=["distance_km","osrm_distance_km","osrm_time_min","origin_lat","origin_lon","dest_lat","dest_lon",
         "raw_distance_km","clean_distance_km","osrm_origin_snap_m","osrm_dest_snap_m"]
    for c in num: d[c]=pd.to_numeric(d[c],errors="coerce")
    check("coordinates_valid",np.isfinite(d[["origin_lat","origin_lon","dest_lat","dest_lon"]]).all().all()
          and d.origin_lat.between(-90,90).all() and d.dest_lat.between(-90,90).all()
          and d.origin_lon.between(-180,180).all() and d.dest_lon.between(-180,180).all())
    check("distances_and_osrm_time_positive",np.isfinite(d[["distance_km","osrm_distance_km","osrm_time_min"]]).all().all()
          and d[["distance_km","osrm_distance_km","osrm_time_min"]].gt(0).all().all())
    a,b,c,e=[np.radians(d[x]) for x in ["origin_lat","origin_lon","dest_lat","dest_lon"]]
    h=np.sin((c-a)/2)**2+np.cos(a)*np.cos(c)*np.sin((e-b)/2)**2
    d["straight_line_km"]=2*6371.0088*np.arcsin(np.sqrt(np.clip(h,0,1)))
    d["recorded_below_straight"]=d.distance_km.add(.01).lt(d.straight_line_km)
    d["osrm_below_straight"]=d.osrm_distance_km.add(.01).lt(d.straight_line_km)
    d["distance_gap_pct_osrm"]=100*(d.distance_km-d.osrm_distance_km).abs()/d.osrm_distance_km
    d["distance_gap_gt20"]=d.distance_gap_pct_osrm.gt(20)
    d["endpoint_only"]=d.osrm_route_match_status.eq("endpoint_only_via_unverified")
    d["snap_gt100"]=d[["osrm_origin_snap_m","osrm_dest_snap_m"]].gt(100).any(axis=1)
    d["snap_missing"]=d[["osrm_origin_snap_m","osrm_dest_snap_m"]].isna().any(axis=1)
    d["raw_clean_conflict"]=d.raw_distance_km.notna()&d.clean_distance_km.notna()&(~np.isclose(d.raw_distance_km,d.clean_distance_km,rtol=0,atol=1e-6))
    d["prior_review"]=d.trip_id.isin(old_review.trip_id)
    check("pair_ids_known",set(pairs.trip_id_forecast).issubset(set(d.trip_id)) and set(pairs.trip_id_live).issubset(set(d.trip_id)))
    # pandas recognizes True/False in the saved CSV; reject unexpected truth values.
    flag=pairs.eligible_time_endpoint_mode.astype(str).str.lower().map({"true":True,"false":False})
    check("pair_eligibility_parse",flag.notna().all())
    high=pairs.loc[flag & pairs.distance_gap_pct_of_forecast.gt(20)]
    highids=set(high.trip_id_forecast)|set(high.trip_id_live)
    d["paired_distance_gap_gt20"]=d.trip_id.isin(highids)
    d["route_numeric_attention"]=d[["recorded_below_straight","osrm_below_straight","distance_gap_gt20",
                                    "snap_gt100","raw_clean_conflict","paired_distance_gap_gt20"]].any(axis=1)
    d["review_union"]=d.prior_review|d.route_numeric_attention|d.endpoint_only
    d["additional_review"]=d.review_union&~d.prior_review
    # Priority for human verification, not a row deletion rule.
    d["review_priority"]=np.select(
        [d.recorded_below_straight|d.osrm_below_straight,
         d.route_numeric_attention,d.endpoint_only,d.prior_review],
        ["P1_PHYSICAL_CHECK","P2_DISTANCE_SNAP_OR_PAIR","P3_ROUTE_GEOMETRY","P4_OTHER_PRIOR_QC"],
        default="P5_NO_TRIGGER_NOT_VERIFIED")
    warning("recorded_distance_below_straight",int(d.recorded_below_straight.sum()),"Review coordinate or recorded distance; 10 m tolerance")
    warning("osrm_distance_below_straight",int(d.osrm_below_straight.sum()),"Review OSRM reference")
    warning("distance_gap_gt20",int(d.distance_gap_gt20.sum()),"OSRM denominator, not necessarily erroneous")
    warning("snap_gt100",int(d.snap_gt100.sum()),"Review snapped endpoint")
    warning("raw_clean_conflict",int(d.raw_clean_conflict.sum()),"Resolve raw/manual-clean provenance")
    warning("endpoint_only_geometry",int(d.endpoint_only.sum()),"No verified via/geometry")
    warning("snap_metadata_missing",int(d.snap_missing.sum()),"Unknown snap, not zero")
    warning("paired_distance_gap_gt20",len(high),"Pairs, not rows; mark both trip IDs")
    warning("new_review_from_pair_union",int(d.additional_review.sum()),"New IDs; preserve rows")
    trace,trace_summary,extra=trace_raw11(d,project_root)
    for _,r in trace_summary.iterrows():
        if r.status!="COMPARED":
            warning("raw_"+str(r.label_type),1,str(r.status))
        else:
            mismatch=int(r.merged_rows-r.eta_equal)+int(r.merged_rows-r.distance_equal)
            warning("raw_value_or_match_gap_"+str(r.label_type),mismatch,"Review unmatched or unequal raw values")
            warning("raw_extra_ok_"+str(r.label_type),int(r.extra_raw_ok),"Raw OK records absent from merged data; no automatic append")
    boolcols=["recorded_below_straight","osrm_below_straight","distance_gap_gt20","snap_gt100","snap_missing",
              "raw_clean_conflict","endpoint_only","prior_review","paired_distance_gap_gt20",
              "route_numeric_attention","review_union","additional_review"]
    grouping=[]
    for keys,g in d.groupby(["route_id","label_type"],sort=False):
        grouping.append({"route_id":keys[0],"label_type":keys[1],"samples":len(g),
                         "recorded_km_min":g.distance_km.min(),"recorded_km_median":g.distance_km.median(),
                         "recorded_km_max":g.distance_km.max(),"osrm_km":g.osrm_distance_km.median(),
                         **{c:int(g[c].sum()) for c in boolcols}})
    by_source=pd.DataFrame(grouping).sort_values(["route_id","label_type"],key=lambda s:route_order(s) if s.name=="route_id" else s)
    reg=[]
    refs=["origin_lat","origin_lon","dest_lat","dest_lon","osrm_distance_km","osrm_time_min","osrm_route_match_status"]
    for route,g in d.groupby("route_id",sort=False):
        r=g.iloc[0]
        consistent=g[refs].nunique(dropna=False).le(1).all()
        names=["recorded_below_straight","osrm_below_straight","distance_gap_gt20","snap_gt100",
               "raw_clean_conflict","paired_distance_gap_gt20","endpoint_only","snap_missing"]
        reasons=";".join(c for c in names if g[c].any()) or "none_from_selected_rules"
        reg.append({"route_id":route,"route_name":r.route_name,"samples":len(g),
                    **{c:r[c] for c in refs},"reference_consistent":bool(consistent),
                    "straight_line_km":r.straight_line_km,
                    "max_snap_m":g[["osrm_origin_snap_m","osrm_dest_snap_m"]].max().max(),
                    "recorded_below_straight":int(g.recorded_below_straight.sum()),
                    "distance_gap_gt20":int(g.distance_gap_gt20.sum()),
                    "snap_gt100":int(g.snap_gt100.sum()),"raw_clean_conflict":int(g.raw_clean_conflict.sum()),
                    "pair_flag_rows":int(g.paired_distance_gap_gt20.sum()),
                    "endpoint_only":int(g.endpoint_only.sum()),"prior_review":int(g.prior_review.sum()),
                    "review_union":int(g.review_union.sum()),"additional_review":int(g.additional_review.sum()),
                    "reasons":reasons,"geometry_verified":"NO_EVIDENCE_IN_INPUT"})
    registry=pd.DataFrame(reg).sort_values("route_id",key=route_order)
    check("route_reference_consistent",registry.reference_consistent.all())
    check("row_count_and_trip_ids_preserved",len(d)==len(clean) and d.trip_id.tolist()==clean.trip_id.tolist())
    check("target_unchanged",np.allclose(d.actual_travel_time,f.target_eta_min))
    check("old_review_retained",set(d.loc[d.prior_review,"trip_id"]).issubset(set(d.loc[d.review_union,"trip_id"])))
    check("pair_flags_include_both",len(highids)==int(d.paired_distance_gap_gt20.sum()))
    tasks=registry[["route_id","route_name","origin_lat","origin_lon","dest_lat","dest_lon","reasons","geometry_verified"]].copy()
    tasks["review_action"]="Verify intended road/via points and route geometry; document result before changing distance/time"
    tasks["evidence_path"]=""
    tasks["verified_via_points"]=""
    tasks["verified_distance_km"]=""
    tasks["verified_time_min"]=""
    tasks["verification_status"]="PENDING"
    rowcols=["trip_id","route_id","label_type","departure_time_full","actual_travel_time","distance_km","osrm_distance_km",
             "osrm_time_min","straight_line_km","distance_gap_pct_osrm","osrm_route_match_status"]+boolcols+["review_priority"]
    return {"11_route_registry.csv":registry,"11_route_source_review.csv":by_source,
            "11_row_quality_flags.csv":d[rowcols],"11_route_review_tasks.csv":tasks,
            "11_raw_trace.csv":trace,"11_raw_trace_summary.csv":trace_summary,
            "11_unmerged_raw.csv":extra,"11_quality_checks.csv":pd.DataFrame(checks)}


def print_review11(tables):
    print("===== 11. ROUTE QUALITY REVIEW =====")
    r=tables["11_route_registry.csv"]
    print("\n===== 1. ROUTE REGISTRY / QC =====")
    print(r[["route_id","samples","straight_line_km","osrm_distance_km","recorded_below_straight",
             "distance_gap_gt20","snap_gt100","raw_clean_conflict","pair_flag_rows","endpoint_only",
             "prior_review","review_union","additional_review"]].round(3).to_string(index=False))
    d=tables["11_row_quality_flags.csv"]
    print("\n===== 2. MUC UU TIEN DOI SOAT (KHONG BO MAU) =====")
    print(d.review_priority.value_counts().to_string())
    print("Tong mau:",len(d),"| Prior review:",int(d.prior_review.sum()),
          "| Review union:",int(d.review_union.sum()),"| New review:",int(d.additional_review.sum()))
    print("\n===== 3. RAW TOMTOM / THOI DIEM THU THAP =====")
    print(tables["11_raw_trace_summary.csv"].round(4).to_string(index=False))
    print("lead_hours = departure UTC - fetched_at UTC. Khong phai thoi gian di chuyen.")
    print("\n===== 4. KIEM TRA =====")
    c=tables["11_quality_checks.csv"];print(c.to_string(index=False))
    print("Tong PASS:",int(c.status.eq("PASS").sum()),"| WARN:",int(c.status.eq("WARN").sum()))
    print("Khong doi khoang cach, ETA, split, model; chua xac minh hinh hoc tuyen.")


def plot_review11(tables):
    r=tables["11_route_registry.csv"]
    fig,ax=plt.subplots(1,2,figsize=(12,4.7),dpi=140)
    x=np.arange(len(r))
    ax[0].bar(x,r.prior_review,color="#94a3b8",label="Prior review")
    ax[0].bar(x,r.additional_review,bottom=r.prior_review,color="#f59e0b",label="New review")
    ax[0].set_xticks(x,r.route_id,rotation=45);ax[0].set_ylabel("Rows")
    ax[0].set_title("Review IDs (not deleted)",fontweight="bold");ax[0].legend(frameon=False)
    flags=["recorded_below_straight","distance_gap_gt20","snap_gt100","raw_clean_conflict","pair_flag_rows","endpoint_only"]
    labels=["Below straight","Gap >20%","Snap >100 m","Raw/clean conflict","Paired gap >20%","Endpoint only"]
    a=r[flags].to_numpy().T
    im=ax[1].imshow(a,aspect="auto",cmap="YlOrRd",vmin=0)
    ax[1].set_xticks(x,r.route_id,rotation=45);ax[1].set_yticks(range(len(labels)),labels)
    for i in range(a.shape[0]):
        for j in range(a.shape[1]):
            if a[i,j]:ax[1].text(j,i,int(a[i,j]),ha="center",va="center",fontsize=7,
                                 color="white" if a[i,j]>a.max()*.68 else "#111827")
    ax[1].set_title("Overlapping warning counts",fontweight="bold")
    fig.colorbar(im,ax=ax[1],shrink=.8)
    fig.suptitle("Route quality review | Evidence required before correction",fontweight="bold")
    fig.tight_layout();return fig


if __name__=="__main__":
    workshop=Path(__file__).resolve().parent
    out=workshop/"output"; root=workshop.parent
    before={name:hash11(out/name) for name in INPUTS_11}
    raw_hash={name:hash11(root/name) for name in RAW_11.values() if (root/name).exists()}
    args=[pd.read_csv(out/name,low_memory=False) for name in INPUTS_11]
    tables=route_review11(*args,root)
    print_review11(tables)
    dest=out/"11_route_quality_review";dest.mkdir(parents=True,exist_ok=True)
    for name,d in tables.items():
        d.to_csv(dest/name,index=False,encoding="utf-8-sig");print("Da xuat:",dest/name)
    fig=plot_review11(tables);fig.savefig(dest/"11_route_quality_review.png",bbox_inches="tight",facecolor="white");plt.close(fig)
    assert before=={name:hash11(out/name) for name in INPUTS_11}
    assert raw_hash=={name:hash11(root/name) for name in RAW_11.values() if (root/name).exists()}
    (dest/"11_review_manifest.json").write_text(json.dumps({"input_hashes":before,"raw_hashes":raw_hash,
        "input_unchanged":True,"review_only":True,"geometry_verified":False,
        "gap_threshold_pct":20,"snap_threshold_m":100,"straight_line_tolerance_km":.01},indent=2),encoding="utf-8")
    print("Da xuat:",dest/"11_route_quality_review.png")
    print("Da xuat:",dest/"11_review_manifest.json")
    print("SHA256 input truoc/sau: KHONG THAY DOI.")
