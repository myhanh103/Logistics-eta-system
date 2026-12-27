"""Step 10: read-only label provenance and matched-source audit, no training."""
from pathlib import Path
import hashlib
import json
from itertools import combinations

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

LABELS = ["map_estimate", "map_api_forecast", "map_api_live"]
DISPLAY = ["Map estimate", "TomTom forecast", "TomTom live"]
TIME_OFFSET_LIMIT_S = 60  # descriptive matching tolerance, not a validity threshold
FIELDS = ["est_time_min", "raw_est_time_min", "clean_est_time_min",
          "map_time_mid_min", "historic_traffic_time_min", "no_traffic_time_min"]
INPUTS = ["03_trips_cleaned.csv", "06_model_features.csv",
          "07_splits/07_split_membership.csv"]
RAW_FILES = ["data/tomtom_trips.csv", "data/tomtom_live.csv",
             "data/raw/tomtom/tomtom_raw.csv", "data/raw/tomtom/tomtom_live_raw.csv"]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def audit_labels(clean, features, membership):
    checks = []
    def check(name, ok, note=""):
        checks.append({"check": name, "status": "PASS" if bool(ok) else "FAIL", "note": note})
        if not ok:
            raise ValueError(f"{name}: FAIL")
    def warn(name, note):
        checks.append({"check": name, "status": "WARN", "note": str(note)})
    check("unique_trip_ids_all_inputs", all(
        x.trip_id.is_unique and x.trip_id.notna().all() for x in [clean, features, membership]))
    check("same_ids_all_inputs", set(clean.trip_id) == set(features.trip_id) == set(membership.trip_id))
    f = features.set_index("trip_id").loc[clean.trip_id].reset_index()
    m = membership.set_index("trip_id").loc[clean.trip_id].reset_index()
    d = clean.copy().reset_index(drop=True)
    check("expected_label_types", set(d.label_type) == set(LABELS))
    keys = ["route_id", "label_type", "departure_time_full"]
    check("identity_metadata_consistent", all(
        np.array_equal(d[c].to_numpy(), f[c].to_numpy()) and
        np.array_equal(d[c].to_numpy(), m[c].to_numpy()) for c in keys))
    for c in ["actual_travel_time", "est_time_min", "osrm_time_min", "osrm_distance_km", "distance_km"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    check("eta_osrm_numbers_positive_finite", np.isfinite(
        d[["actual_travel_time","osrm_time_min","osrm_distance_km","distance_km"]]).all().all()
        and d[["actual_travel_time","osrm_time_min","osrm_distance_km","distance_km"]].gt(0).all().all())
    check("target_eta_matches_clean_label",
          np.allclose(d.actual_travel_time, f.target_eta_min, rtol=1e-9, atol=1e-9))
    check("target_factor_matches_clean_label",
          np.allclose(d.actual_travel_time / d.osrm_time_min, f.target_factor, rtol=1e-9, atol=1e-9))
    d["ts"] = pd.to_datetime(d.departure_time_full, format="mixed", errors="coerce")
    check("all_departure_times_parse", d.ts.notna().all())
    d["bucket_15m"] = d.ts.dt.floor("15min")
    check("unique_route_bucket_label", not d.duplicated(["route_id", "bucket_15m", "label_type"]).any())
    d["needs_review"] = f.needs_review
    check("review_metadata_consistent", np.array_equal(f.needs_review, m.needs_review))
    d["eta_factor"] = d.actual_travel_time / d.osrm_time_min
    d["period_split"], d["global_split"] = m.period_split, m.global_split

    source_rows, lineage = [], []
    for lab in LABELS:
        g = d[d.label_type.eq(lab)]
        y = g.actual_travel_time
        source_rows.append({"label_type": lab, "samples": len(g), "routes": g.route_id.nunique(),
                            "first_time": g.ts.min(), "last_time": g.ts.max(),
                            "median_eta_min": y.median(), "median_factor": g.eta_factor.median(),
                            "review_rows": int(g.needs_review.sum()),
                            "period_train": int(g.period_split.eq("train").sum()),
                            "period_test": int(g.period_split.eq("test").sum()),
                            "global_train": int(g.global_split.eq("train").sum()),
                            "global_test": int(g.global_split.eq("test").sum()),
                            "travel_mode_values": ";".join(sorted(g.travel_mode.dropna().astype(str).unique())),
                            "travel_mode_nonmissing": int(g.travel_mode.notna().sum()),
                            "source_files": ";".join(sorted(g.merge_source.dropna().astype(str).unique()))})
        for col in FIELDS:
            v = pd.to_numeric(g[col], errors="coerce")
            valid = v.notna() & np.isfinite(v)
            equal = np.isclose(y[valid], v[valid], rtol=0, atol=1e-6)
            lineage.append({"label_type": lab, "field": col, "available": int(valid.sum()),
                            "equal_to_eta": int(equal.sum()),
                            "equal_pct_of_available": 100*equal.mean() if valid.any() else np.nan,
                            "median_abs_gap_min": (y[valid]-v[valid]).abs().median() if valid.any() else np.nan})
    source = pd.DataFrame(source_rows)
    lineage = pd.DataFrame(lineage)
    copy_count = int(np.isclose(d.actual_travel_time, d.est_time_min, rtol=0, atol=1e-6).sum())
    warn("proxy_label_not_vehicle_measurement",
         f"actual_travel_time equals est_time_min in {copy_count}/{len(d)} rows; provenance still proxy, not vehicle ground truth")
    warn("forecast_issue_time_unverified", "departure_time_full is not proven to be forecast issue time")
    warn("manual_travel_mode_unknown", f"{int(d.label_type.eq('map_estimate').sum())} manual rows; mode must be verified from source")

    # Coverage by same departure bucket and route; no date shifting or nearest-neighbor across months.
    keys = ["route_id", "bucket_15m"]
    counts = d.groupby(keys+["label_type"]).size().unstack(fill_value=0)
    coverage = []
    for a,b in combinations(LABELS,2):
        ka, kb = counts[a].gt(0), counts[b].gt(0)
        both = ka & kb
        coverage.append({"label_a": a, "label_b": b, "buckets_a": int(ka.sum()),
                         "buckets_b": int(kb.sum()), "same_route_bucket_pairs": int(both.sum()),
                         "routes_in_pairs": int(counts.index.get_level_values("route_id")[both].nunique())})
    coverage = pd.DataFrame(coverage)
    keep = keys + ["trip_id", "ts", "actual_travel_time", "distance_km", "osrm_distance_km",
                   "osrm_time_min", "origin_lat", "origin_lon", "dest_lat", "dest_lon",
                   "travel_mode", "period_split", "global_split", "needs_review"]
    forecast = d[d.label_type.eq("map_api_forecast")][keep]
    live = d[d.label_type.eq("map_api_live")][keep]
    pairs = forecast.merge(live, on=keys, suffixes=("_forecast","_live"), validate="one_to_one")
    pairs["live_minus_forecast_time_s"] = (pairs.ts_live-pairs.ts_forecast).dt.total_seconds()
    pairs["same_time_within_60s"] = pairs.live_minus_forecast_time_s.abs().le(TIME_OFFSET_LIMIT_S)
    pairs["live_minus_forecast_eta_min"] = pairs.actual_travel_time_live-pairs.actual_travel_time_forecast
    pairs["abs_eta_gap_min"] = pairs.live_minus_forecast_eta_min.abs()
    pairs["distance_gap_pct_of_forecast"] = 100*(pairs.distance_km_live-pairs.distance_km_forecast).abs()/pairs.distance_km_forecast
    coord = ["origin_lat","origin_lon","dest_lat","dest_lon"]
    coord_same = np.ones(len(pairs),dtype=bool)
    for c in coord:
        coord_same &= np.isclose(pairs[c+"_forecast"],pairs[c+"_live"],rtol=0,atol=1e-6)
    pairs["same_endpoints"] = coord_same
    pairs["same_reported_mode"] = pairs.travel_mode_forecast.eq(pairs.travel_mode_live) & pairs.travel_mode_forecast.notna()
    pairs["same_osrm_reference"] = np.isclose(pairs.osrm_time_min_forecast,pairs.osrm_time_min_live) & np.isclose(
        pairs.osrm_distance_km_forecast,pairs.osrm_distance_km_live)
    pairs["eligible_time_endpoint_mode"] = pairs.same_time_within_60s & pairs.same_endpoints & pairs.same_reported_mode
    check("pairs_unique_and_in_inputs", pairs.trip_id_forecast.is_unique and pairs.trip_id_live.is_unique
          and set(pairs.trip_id_forecast).issubset(set(forecast.trip_id))
          and set(pairs.trip_id_live).issubset(set(live.trip_id)))
    check("paired_buckets_not_split_between_train_test",
          pairs.period_split_forecast.eq(pairs.period_split_live).all() and
          pairs.global_split_forecast.eq(pairs.global_split_live).all())
    pair_summary=[]
    for route,g in [("ALL",pairs), *list(pairs.groupby("route_id",sort=True))]:
        valid=g[g.eligible_time_endpoint_mode]
        gap=valid.abs_eta_gap_min
        pair_summary.append({"route_id": route,"bucket_pairs":len(g),"eligible_pairs":len(valid),
                             "mean_abs_eta_gap_min":gap.mean(),"median_abs_eta_gap_min":gap.median(),
                             "p90_abs_eta_gap_min":gap.quantile(.9),"max_abs_eta_gap_min":gap.max(),
                             "live_minus_forecast_mean_min":valid.live_minus_forecast_eta_min.mean(),
                             "within_1min_pct":100*gap.le(1+1e-9).mean(),
                             "distance_gap_gt20_rows":int(valid.distance_gap_pct_of_forecast.gt(20).sum()),
                             "max_abs_time_offset_s":valid.live_minus_forecast_time_s.abs().max()})
    pair_summary=pd.DataFrame(pair_summary)
    warn("source_pairs_not_ground_truth", "same bucket/endpoints/mode cannot establish same route geometry or forecast issuance time")
    nonoverlap=int(coverage.loc[coverage.label_a.eq("map_estimate"),"same_route_bucket_pairs"].sum())
    if nonoverlap==0:
        warn("manual_no_concurrent_api_pairs","Manual and API periods do not overlap; no empirical source correction")
    n_dist=int(pairs.loc[pairs.eligible_time_endpoint_mode,"distance_gap_pct_of_forecast"].gt(20).sum())
    if n_dist:
        warn("paired_reported_distance_gap_gt20",f"{n_dist} eligible pairs; review route geometry, not delete")
    
    # Reported arrival is clock-only. The implied elapsed time assumes arrival on
    # departure day or following day. It must NOT be substituted as measured ETA.
    manual=d[d.label_type.eq("map_estimate")].copy()
    arrival=manual.reported_arrival_time.astype("string").str.strip()
    parts=arrival.str.extract(r"^(\d{1,2}):(\d{2})$")
    h=pd.to_numeric(parts[0],errors="coerce"); minute=pd.to_numeric(parts[1],errors="coerce")
    valid=h.between(0,23)&minute.between(0,59)
    departure_clock=manual.ts.dt.hour*60+manual.ts.dt.minute+manual.ts.dt.second/60
    arrival_clock=(h*60+minute).where(valid)
    arr=manual[["trip_id","route_id","departure_time_full","reported_arrival_time","actual_travel_time","needs_review"]].copy()
    arr["clock_parse_valid"]=valid
    arr["next_day_assumed"]=valid & arrival_clock.lt(departure_clock)
    arr["clock_implied_duration_min"]=(arrival_clock-departure_clock)%1440
    arr["clock_minus_eta_min"]=arr.clock_implied_duration_min-arr.actual_travel_time
    arr["abs_clock_eta_gap_min"]=arr.clock_minus_eta_min.abs()
    summary=[]
    for route,g in [("ALL",arr),*list(arr.groupby("route_id",sort=True))]:
        q=g[g.clock_parse_valid]
        summary.append({"route_id":route,"samples":len(g),"clock_valid":len(q),
                        "next_day_assumed":int(q.next_day_assumed.sum()),
                        "clock_duration_median_min":q.clock_implied_duration_min.median(),
                        "median_abs_clock_eta_gap_min":q.abs_clock_eta_gap_min.median(),
                        "equals_eta_rows":int(np.isclose(q.abs_clock_eta_gap_min,0,rtol=0,atol=1e-6).sum())})
    arrival_summary=pd.DataFrame(summary)
    warn("reported_arrival_clock_not_verified","Clock-only arrival is not evidence of actual measured arrival; never derive new target from it")

    common_routes=sorted(set.intersection(*(set(d.loc[d.label_type.eq(l),"route_id"]) for l in LABELS)),
                        key=lambda x:int(x[1:]))
    common=d[d.route_id.isin(common_routes)]
    route_source=(common.groupby(["route_id","label_type"]).agg(
        samples=("trip_id","size"),median_eta_min=("actual_travel_time","median"),
        median_factor=("eta_factor","median")).reset_index())
    check("source_profile_preserves_all_rows", source.samples.sum()==len(d))
    check("no_rows_removed_or_relabelled", len(d)==len(clean) and d.trip_id.tolist()==clean.trip_id.tolist()
          and np.allclose(d.actual_travel_time,f.target_eta_min))
    tables={"10_source_profile.csv":source,"10_label_lineage.csv":lineage,
            "10_pair_coverage.csv":coverage,"10_forecast_live_pairs.csv":pairs,
            "10_forecast_live_summary.csv":pair_summary,"10_manual_arrival_audit.csv":arr,
            "10_manual_arrival_summary.csv":arrival_summary,"10_common_route_source.csv":route_source,
            "10_audit_checks.csv":pd.DataFrame(checks)}
    return tables


def inspect_raw_schemas(project_root):
    """Optional file headers only; timestamp names are candidates, not verified semantics."""
    rows=[]
    for rel in RAW_FILES:
        path=project_root/rel
        if not path.exists():
            rows.append({"file":rel,"status":"NOT_AVAILABLE","candidate_timestamp_columns":"","columns":""})
            continue
        try:
            cols=pd.read_csv(path,nrows=0).columns.tolist()
        except Exception as exc:
            rows.append({"file":rel,"status":"READ_ERROR_"+type(exc).__name__,
                         "candidate_timestamp_columns":"","columns":""})
            continue
        tokens=("timestamp","collected","requested","request_at","issued","fetched","retrieved",
                "generated","observed","departure","arrival","date","datetime","created_at","query_time","recorded_at")
        candidates=[c for c in cols if any(t in c.lower() for t in tokens)]
        rows.append({"file":rel,"status":"HEADER_READ","candidate_timestamp_columns":";".join(candidates),
                     "columns":";".join(cols)})
    return pd.DataFrame(rows)


def print_audit(tables, raw_schemas):
    print("===== 10. LABEL & SOURCE AUDIT =====")
    print("\n===== 1. NGUON NHAN VA THOI GIAN =====")
    s=tables["10_source_profile.csv"]
    print(s[["label_type","samples","routes","first_time","last_time","median_eta_min",
             "review_rows","period_train","period_test","global_train","global_test"]].round(3).to_string(index=False))
    print("\n===== 2. DOI CHIEU CAC COT NHAN =====")
    a=tables["10_label_lineage.csv"]
    print(a[a.available.gt(0)].round(3).to_string(index=False))
    print("\n===== 3. CAP CUNG TUYEN VA BUCKET 15 PHUT =====")
    print(tables["10_pair_coverage.csv"].to_string(index=False))
    print("\n===== 4. TOMTOM LIVE VS FORECAST (KHONG PHAI MAE XE THAT) =====")
    print(tables["10_forecast_live_summary.csv"].round(3).to_string(index=False))
    print("\n===== 5. GIO DEN GHI TAY: CHI KIEM TRA NGU NGHIA =====")
    print(tables["10_manual_arrival_summary.csv"].head(1).round(3).to_string(index=False))
    print("\n===== 6. FILE RAW (TUY CHON) =====")
    print(raw_schemas[["file","status","candidate_timestamp_columns"]].to_string(index=False))
    print("\n===== 7. KIEM TRA =====")
    ch=tables["10_audit_checks.csv"];print(ch.to_string(index=False))
    print("Tong PASS:",int(ch.status.eq("PASS").sum()),"| WARN:",int(ch.status.eq("WARN").sum()))
    print("Chi audit. Khong sua nhan, khong bo mau, khong fit, khong doi split hay model.")
    

def make_audit_figure(tables):
    paired=tables["10_forecast_live_summary.csv"].query("route_id != 'ALL'")
    candidate=tables["10_common_route_source.csv"]
    fig,axes=plt.subplots(1,2,figsize=(12,4.5),dpi=140)
    bars=axes[0].bar(paired.route_id,paired.mean_abs_eta_gap_min,color="#2563eb")
    axes[0].bar_label(bars,fmt="%.2f",padding=3)
    axes[0].set_ylim(0,max(1,paired.mean_abs_eta_gap_min.max()*1.25))
    axes[0].set_ylabel("Mean absolute label gap (min)")
    axes[0].set_title("Matched forecast vs live",fontweight="bold")
    p=candidate.pivot(index="route_id",columns="label_type",values="median_eta_min")
    x=np.arange(len(p))
    for i,(lab,name,color) in enumerate(zip(LABELS,DISPLAY,["#eab308","#2563eb","#16a34a"])):
        bar=axes[1].bar(x+(i-1)*.25,p[lab],width=.24,label=name,color=color)
        axes[1].bar_label(bar,fmt="%.1f",padding=2,fontsize=8)
    axes[1].set_xticks(x,p.index);axes[1].set_ylabel("Median label ETA (min)")
    axes[1].set_ylim(0,p.max().max()*1.22);axes[1].set_title("Common routes, different collection dates",fontweight="bold")
    axes[1].legend(fontsize=8,frameon=False,loc="upper left")
    for a in axes:
        a.grid(axis="y",alpha=.13);a.set_axisbelow(True)
        a.spines[["top","right"]].set_visible(False)
    fig.suptitle("Label-source audit | proxies, not measured trips",fontweight="bold")
    fig.tight_layout()
    return fig


if __name__=="__main__":
    workshop=Path(__file__).resolve().parent
    output=workshop/"output"
    before={name:sha256(output/name) for name in INPUTS}
    clean,features,membership=[pd.read_csv(output/name,low_memory=False) for name in INPUTS]
    tables=audit_labels(clean,features,membership)
    raw_schemas=inspect_raw_schemas(workshop.parent)
    tables["10_raw_schema_inventory.csv"]=raw_schemas
    print_audit(tables,raw_schemas)
    out=output/"10_label_source_audit";out.mkdir(parents=True,exist_ok=True)
    for name,table in tables.items():
        table.to_csv(out/name,index=False,encoding="utf-8-sig")
        print("Da xuat:", out/name)
    fig=make_audit_figure(tables);fig.savefig(out/"10_label_source_audit.png",bbox_inches="tight",facecolor="white");plt.close(fig)
    after={name:sha256(output/name) for name in INPUTS}
    if before!=after:
        raise RuntimeError("Input files changed during audit")
    receipt={"input_sha256":before,"inputs_unchanged":True,"analysis_only":True,
             "old_holdouts_already_observed":True,"matching_rule":"same route and 15-min departure bucket; eligible if <=60 seconds, same endpoints/mode; geometry and issue time unverified",
             "arrival_rule":"clock-only modulo 24 hours, not a new target"}
    (out/"10_audit_manifest.json").write_text(json.dumps(receipt,indent=2),encoding="utf-8")
    print("Da xuat:",out/"10_label_source_audit.png")
    print("Da xuat:",out/"10_audit_manifest.json")
    print("SHA256 input truoc/sau: KHONG THAY DOI.")
