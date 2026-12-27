from pathlib import Path
import json
import math
import numpy as np
import pandas as pd


def split_data(f, schema, test_fraction=0.20):
    # Chia theo timestamp, tuyet doi khong su dung gia tri nhan de chon moc cat.
    if not 0 < test_fraction < 1:
        raise ValueError("test_fraction phai nam trong (0,1)")
    if not f.trip_id.is_unique or f.trip_id.isna().any():
        raise ValueError("Trip ID trung hoac thieu")
    feature_sets = [schema["baseline_features"],schema["engineered_features"]]
    forbidden = set(schema["target_columns"] + schema["metadata_columns"])
    if any(set(cols)&forbidden for cols in feature_sets):
        raise ValueError("Schema co target/metadata trong X")
    required = set(schema["metadata_columns"]+schema["target_columns"]+feature_sets[0]+feature_sets[1])
    if not required.issubset(f.columns) or f[list(required)].isna().any().any():
        raise ValueError("Thieu cot/gia tri feature, target hoac metadata")
    t = pd.to_datetime(f["departure_time_full"], format="mixed", errors="coerce")
    if t.isna().any():
        raise ValueError("Thoi gian khong hop le")
    # Gop cung khung gio 15 phut, bao gom mau API live co giay chenh lech.
    bucket = t.dt.floor("15min")
    label = f["label_type"]
    expected_labels = {"map_estimate","map_api_forecast","map_api_live"}
    if set(label) != expected_labels:
        raise ValueError("Loai nhan da thay doi; can thiet ke lai cach chia")
    mapped_periods = {"map_estimate":"estimate_period",
                      "map_api_forecast":"tomtom_period",
                      "map_api_live":"tomtom_period"}
    period = label.map(mapped_periods)
    if not bucket[period.eq("estimate_period")].max() < bucket[period.eq("tomtom_period")].min():
        raise ValueError("Hai giai doan da chong lan; can doi soat thiet ke moc cat")

    # Lay bucket cua mau thu ceil(20% N) tinh tu cuoi; giu toan bo bucket o test.
    def cutoff_for_min_test(values):
        ordered = values.sort_values()
        goal = math.ceil(len(ordered)*test_fraction)
        if len(ordered)<2 or goal>=len(ordered):
            raise ValueError("Khong du mau de chia")
        cutoff = ordered.iloc[-goal]
        if not ordered.lt(cutoff).any():
            raise ValueError("Khong co bucket train truoc moc cat")
        return cutoff
    candidate_cutoffs = {s:cutoff_for_min_test(bucket[label.eq(s)]) for s in sorted(expected_labels)}

    # A: cung moc cat cho forecast/live de khong chia tach mot khung gio giua hai nguon.
    # Chon moc som hon, bao dam ca hai nguon co >=20% test.
    cuts = {"estimate_period":candidate_cutoffs["map_estimate"],
            "tomtom_period":min(candidate_cutoffs["map_api_forecast"],candidate_cutoffs["map_api_live"])}
    period_test = bucket.ge(period.map(cuts))
    # B: mot moc cat toan cuc, danh gia du lieu tuong lai theo departure_time_full.
    global_cut = cutoff_for_min_test(bucket)
    global_test = bucket.ge(global_cut)

    membership = f[["trip_id","route_id","label_type","departure_time_full","needs_review"]].copy()
    membership["period"] = period
    membership["bucket_15min"] = bucket.dt.strftime("%Y-%m-%d %H:%M:%S")
    membership["period_split"] = np.where(period_test,"test","train")
    membership["global_split"] = np.where(global_test,"test","train")

    splits={}
    summaries=[]
    by_source=[]
    by_route_source=[]
    check_rows=[]
    def check(protocol,name,ok,detail):
        check_rows.append({"protocol":protocol,"check":name,
                           "status":"PASS" if bool(ok) else "FAIL","detail":detail})

    for protocol, mask in [("period",period_test),("global",global_test)]:
        train=f.loc[~mask].sort_values(["departure_time_full","trip_id"],kind="stable").copy()
        test=f.loc[mask].sort_values(["departure_time_full","trip_id"],kind="stable").copy()
        splits[f"07_train_{protocol}.csv"]=train
        splits[f"07_test_{protocol}.csv"]=test
        train_ids,test_ids=set(train.trip_id),set(test.trip_id)
        check(protocol,"nonempty_train_test",len(train)>0 and len(test)>0,"Ca hai tap co du lieu.")
        check(protocol,"all_rows_preserved",len(train)+len(test)==len(f) and train_ids|test_ids==set(f.trip_id),"Moi mau chi duoc phan vao mot tap.")
        check(protocol,"no_trip_id_overlap",not(train_ids&test_ids),"Khong trung trip_id.")
        check(protocol,"no_15min_bucket_overlap",not(set(bucket[~mask])&set(bucket[mask])),"Khong tach timestamp 15 phut giua train/test.")
        check(protocol,"test_routes_known_in_train",set(test.route_id).issubset(set(train.route_id)),"Tuyen test da co trong train.")
        check(protocol,"feature_target_metadata_disjoint",all(not(set(x)&forbidden) for x in feature_sets),"X lay theo allowlist.")
        check(protocol,"review_count_preserved",int(train.needs_review.sum()+test.needs_review.sum())==int(f.needs_review.sum()),"Khong loai mau co canh bao.")
        check(protocol,"columns_preserved",list(train.columns)==list(f.columns) and list(test.columns)==list(f.columns),"Giu 19 cot; encoder chua fit.")
        if protocol=="period":
            for p in cuts:
                g=period.eq(p)
                check(protocol,"chronology_"+p,t[g&~mask].max()<t[g&mask].min(),"Moi giai doan: max(train) < min(test).")
            check(protocol,"all_13_routes_in_both",train.route_id.nunique()==test.route_id.nunique()==13,"Muc tieu danh gia du 13 tuyen.")
            check(protocol,"all_3_labels_in_both",set(train.label_type)==set(test.label_type)==expected_labels,"Du ca ba loai nhan.")
            check(protocol,"at_least_target_fraction_per_label",
                  all((mask&label.eq(s)).sum()>=math.ceil(label.eq(s).sum()*test_fraction) for s in expected_labels),
                  "Test it nhat 20% moi loai nhan, do cat theo bucket va moc chung.")
        else:
            check(protocol,"strict_global_chronology",t[~mask].max()<t[mask].min(),"Moi mau train som hon moi mau test.")
            check(protocol,"at_least_target_fraction_overall",mask.sum()>=math.ceil(len(f)*test_fraction),"Test it nhat 20% toan bo.")
        for subset,selected in [("train",~mask),("test",mask)]:
            sub=f.loc[selected]
            summaries.append({"protocol":protocol,"subset":subset,"samples":len(sub),
                              "percent":100*len(sub)/len(f),"routes":sub.route_id.nunique(),
                              "label_types":sub.label_type.nunique(),"first_time":t[selected].min(),
                              "last_time":t[selected].max(),"review_rows":int(sub.needs_review.sum())})
            for s in sorted(expected_labels):
                grp=sub[sub.label_type.eq(s)]
                by_source.append({"protocol":protocol,"subset":subset,"label_type":s,
                                  "samples":len(grp),"routes":grp.route_id.nunique()})
        for (r,s),g in f.groupby(["route_id","label_type"]):
            n_test=int(mask.loc[g.index].sum())
            by_route_source.append({"protocol":protocol,"route_id":r,"label_type":s,
                                    "total":len(g),"train":len(g)-n_test,"test":n_test,
                                    "test_pct":100*n_test/len(g)})

    summary=pd.DataFrame(summaries)
    source_summary=pd.DataFrame(by_source)
    route_source=pd.DataFrame(by_route_source)
    checks=pd.DataFrame(check_rows)
    if checks.status.eq("FAIL").any():
        raise ValueError("Split that bai: "+", ".join(checks.loc[checks.status.eq("FAIL"),"check"]))
    manifest = {
        "input":"06_model_features.csv",
        "target_test_fraction":test_fraction,
        "bucket_minutes":15,
        "source_specific_candidate_cutoffs":{s:str(c) for s,c in candidate_cutoffs.items()},
        "period_cutoffs":{p:str(c) for p,c in cuts.items()},
        "global_cutoff":str(global_cut),
        "primary_protocol":"period",
        "period_meaning":"Within-period chronological holdout covering all 13 routes and 3 label types; NOT global future evaluation. Same cutoff for TomTom forecast/live. Test ratio may exceed 20%.",
        "global_meaning":"Strict global chronological holdout using departure_time_full. Test may omit routes and label types.",
        "feature_schema":schema,
        "training_rules":["Use only one allowlist for X. Choose one y; target_factor or target_eta_min.",
                          "Fit encoder and all learned transforms on TRAIN only. Fit tuning/validation within TRAIN; do not tune with test.",
                          "Compare baseline and engineered features using the same split and same target. Report protocol results separately.",
                          "QC metadata retained, no warning rows removed. No temporal embargo beyond 15-minute buckets.",
                          "Labels are estimates/forecasts. This does not validate real vehicle travel times; forecast issuance time is not separately verified."]
    }
    return splits,membership,summary,source_summary,route_source,checks,manifest


def print_splits(summary,source_summary,checks,manifest):
    print("===== 07. DATA SPLITTING =====")
    print("Moc cat theo giai doan:")
    for period,cutoff in manifest["period_cutoffs"].items():
        print(f"  {period}: {cutoff}")
    print("Moc cat toan cuc:",manifest["global_cutoff"])
    print("\n===== TONG HOP TRAIN/TEST =====")
    display=summary.copy()
    display["percent"]=display["percent"].round(2)
    print(display.to_string(index=False))
    print("\n===== PHAN BO THEO LOAI NHAN =====")
    counts=source_summary.pivot(index=["protocol","label_type"],columns="subset",values="samples").reset_index()
    print(counts[["protocol","label_type","train","test"]].to_string(index=False))
    print("\n===== KIEM TRA SPLIT =====")
    print(checks[["protocol","check","status"]].to_string(index=False))
    print("Tong PASS:",int(checks.status.eq("PASS").sum()),"/",len(checks))
    print("\nLuu y: period chi theo thoi gian TUNG giai doan, khong phai du bao tuong lai toan cuc.")
    print("Global train som hon global test; nhung test khong danh gia du moi tuyen/nguon.")
    print("Chua fit encoder, chua huan luyen; giu nguyen 2 target va metadata.")


if __name__ == "__main__":
    root=Path(__file__).resolve().parents[1]
    output=root/"ml_workshop"/"output"
    checks_06=pd.read_csv(output/"06_feature_checks.csv")
    if not checks_06.status.eq("PASS").all():
        raise ValueError("Buoc 06 co loi")
    f=pd.read_csv(output/"06_model_features.csv",low_memory=False)
    schema=json.loads((output/"06_feature_schema.json").read_text(encoding="utf-8"))
    splits,membership,summary,source_summary,route_source,checks,manifest=split_data(f,schema)
    print_splits(summary,source_summary,checks,manifest)
    out=output/"07_splits"
    out.mkdir(parents=True,exist_ok=True)
    tables={**splits,"07_split_membership.csv":membership,"07_split_summary.csv":summary,
            "07_split_source_summary.csv":source_summary,"07_split_route_source.csv":route_source,
            "07_split_checks.csv":checks}
    for filename,table in tables.items():
        table.to_csv(out/filename,index=False,encoding="utf-8-sig")
        print("Da xuat:",out/filename)
    p=out/"07_split_manifest.json"
    p.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Da xuat:",p)
