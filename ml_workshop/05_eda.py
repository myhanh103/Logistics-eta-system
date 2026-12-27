from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

LABELS = ["map_estimate", "map_api_forecast", "map_api_live"]
NAMES = {"map_estimate": "Map estimate", "map_api_forecast": "TomTom forecast",
         "map_api_live": "TomTom live"}
COLORS = {"map_estimate": "#eab308", "map_api_forecast": "#2563eb", "map_api_live": "#16a34a"}


def build_eda(df, review_ids):
    # Phan tich mo ta; khong thay doi file dau vao, khong tao feature tu nhan.
    d = df.copy()
    d["departure_dt"] = pd.to_datetime(d["departure_time_full"], format="mixed", errors="coerce")
    if d["departure_dt"].isna().any() or d["osrm_time_min"].le(0).any():
        raise ValueError("Can kiem dinh lai ngay gio hoac OSRM")
    d["day"] = d["departure_dt"].dt.normalize()
    d["eta_ratio"] = d["actual_travel_time"] / d["osrm_time_min"]
    d["needs_review"] = d["trip_id"].isin(review_ids)
    order = sorted(d["route_id"].unique(), key=lambda x: int(x[1:]))
    sources = [label for label in LABELS if label in set(d["label_type"])]
    common = sorted(set.intersection(*(set(d.loc[d.label_type.eq(s), "route_id"]) for s in sources)),
                    key=lambda x: int(x[1:]))
    comparable = d[d["route_id"].isin(common)].copy()

    source = d.groupby("label_type").agg(
        samples=("trip_id","size"), routes=("route_id","nunique"),
        first_date=("day","min"), last_date=("day","max"),
        eta_min=("actual_travel_time","min"), eta_median=("actual_travel_time","median"),
        eta_mean=("actual_travel_time","mean"), eta_max=("actual_travel_time","max"),
        ratio_median=("eta_ratio","median"), review_rows=("needs_review","sum")
    ).reindex(sources).reset_index()
    source["review_pct"] = 100*source["review_rows"]/source["samples"]
    route_source = d.groupby(["route_id","label_type"]).agg(
        samples=("trip_id","size"), eta_median=("actual_travel_time","median"),
        eta_mean=("actual_travel_time","mean"), ratio_median=("eta_ratio","median"),
        osrm_distance_km=("osrm_distance_km","first"), osrm_time_min=("osrm_time_min","first"),
        review_rows=("needs_review","sum")
    ).reset_index().sort_values(["route_id","label_type"],key=lambda s:s.map({r:i for i,r in enumerate(order)}) if s.name=="route_id" else s)

    daily = (d.groupby(["day","label_type"]).size().unstack(fill_value=0)
             .reindex(pd.date_range(d.day.min(),d.day.max(),freq="D"),fill_value=0)
             .reindex(columns=sources,fill_value=0))
    daily.index.name = "date"

    # So sanh cung nhom tuyen, nhung khong cung thoi gian thu thap.
    hourly = []
    groups = [("all_routes", d), ("common_routes", comparable)]
    peak_weekend = []
    for scope, subset in groups:
        h = subset.groupby(["label_type","hour"]).agg(
            samples=("trip_id","size"), eta_median=("actual_travel_time","median"),
            ratio_median=("eta_ratio","median")).reset_index()
        h.insert(0,"scope",scope)
        hourly.append(h)
        for field in ["is_peak","is_weekend"]:
            g = subset.groupby(["label_type",field]).agg(
                samples=("trip_id","size"), eta_median=("actual_travel_time","median"),
                ratio_median=("eta_ratio","median")).reset_index().rename(columns={field:"value"})
            g.insert(0,"group",field)
            g.insert(0,"scope",scope)
            peak_weekend.append(g)
    hourly = pd.concat(hourly,ignore_index=True)
    peak_weekend = pd.concat(peak_weekend,ignore_index=True)

    # Pearson chi la lien he mo ta; khong dung de ket luan nhan qua.
    candidates = ["osrm_distance_km","osrm_time_min","hour","day_of_week","is_peak","is_weekend"]
    corr = []
    for name, subset in [("all", d)] + [(s,d[d.label_type.eq(s)]) for s in sources]:
        for col in candidates:
            valid = subset[[col,"actual_travel_time"]].dropna()
            r = valid[col].corr(valid["actual_travel_time"]) if len(valid)>1 and valid[col].nunique()>1 and valid["actual_travel_time"].nunique()>1 else np.nan
            corr.append({"label_type":name,"candidate":col,"pearson_r":r,"samples":len(valid)})
    correlations = pd.DataFrame(corr)
    tables = {"05_source_summary.csv":source, "05_route_source_summary.csv":route_source,
              "05_daily_coverage.csv":daily.reset_index(), "05_hourly_summary.csv":hourly,
              "05_peak_weekend_summary.csv":peak_weekend, "05_candidate_correlations.csv":correlations}
    return d, comparable, order, sources, common, tables


def make_eda_figures(d, comparable, order, sources, common, tables):
    figs = {}
    def style(ax):
        ax.spines[["top","right"]].set_visible(False)
        ax.set_axisbelow(True)
        ax.grid(axis="y",alpha=.15)
    def title(ax,text):
        ax.set_title(text,loc="left",fontweight="bold",fontsize=13)
    def finish(fig):
        fig.tight_layout()
        return fig

    # 1. Kiem tra phan bo theo thoi gian, khong noi qua ngay thieu.
    daily = tables["05_daily_coverage.csv"]
    fig,ax = plt.subplots(figsize=(12,4.4),dpi=150)
    bottom = np.zeros(len(daily))
    for s in sources:
        values = daily[s].to_numpy()
        ax.bar(daily["date"],values,bottom=bottom,color=COLORS[s],width=.88,label=NAMES[s])
        bottom += values
    ax.xaxis.set_major_locator(mdates.WeekdayLocator(interval=1))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    plt.setp(ax.get_xticklabels(),rotation=40,ha="right")
    title(ax,"Phạm vi thu thập theo ngày")
    ax.set_ylabel("Số mẫu/ngày"); ax.set_xlabel("Ngày xuất phát (2026)")
    ax.legend(ncol=3,loc="upper center",bbox_to_anchor=(.5,-.23),frameon=False)
    style(ax); figs["01_daily_coverage.png"]=finish(fig)

    # 2. Bang phan bo tuyen theo nguon.
    route_counts = pd.crosstab(d["route_id"],d["label_type"]).reindex(index=order,columns=sources,fill_value=0)
    fig,ax = plt.subplots(figsize=(12,4.5),dpi=150)
    bottom = np.zeros(len(order))
    for s in sources:
        val = route_counts[s].to_numpy()
        ax.bar(order,val,bottom=bottom,color=COLORS[s],width=.72,label=NAMES[s])
        bottom += val
    ax.bar_label(ax.containers[-1],labels=[f"{int(x):,}" for x in bottom],padding=4,fontsize=9)
    title(ax,"Phân bố mẫu theo tuyến và loại nhãn")
    ax.set_ylabel("Số mẫu");ax.set_ylim(0,max(bottom)*1.17)
    ax.legend(ncol=3,loc="upper center",bbox_to_anchor=(.5,-.12),frameon=False)
    style(ax);figs["02_route_source_coverage.png"]=finish(fig)

    # 3. Phan bo nhan ETA tren toan bo va tren cac tuyen chung.
    fig,axes=plt.subplots(1,2,figsize=(12,4.7),dpi=150,sharey=True)
    for ax,subset,heading in zip(axes,[d,comparable],["Tất cả 13 tuyến","Chỉ các tuyến chung: "+", ".join(common)]):
        vals=[subset.loc[subset.label_type.eq(s),"actual_travel_time"].to_numpy() for s in sources]
        bp=ax.boxplot(vals,patch_artist=True,showfliers=True,flierprops={"marker":"o","markersize":2.5,"markerfacecolor":"#64748b","markeredgecolor":"none","alpha":.35},medianprops={"color":"#111827","linewidth":2})
        for patch,s in zip(bp["boxes"],sources):
            patch.set_facecolor(COLORS[s]);patch.set_alpha(.72)
        ax.set_xticks(range(1,len(sources)+1),[NAMES[s]+"\n(n="+str(len(v))+")" for s,v in zip(sources,vals)],fontsize=8)
        title(ax,heading);style(ax)
    axes[0].set_ylabel("Nhãn ETA (phút)")
    fig.suptitle("Phân bố nhãn ETA theo nguồn — điểm ngoài râu không tự động là lỗi",fontweight="bold",fontsize=14)
    figs["03_eta_distribution.png"]=finish(fig)

    # 4. Thay doi theo gio, chi tren nhom tuyen cung co du 3 nguon.
    h = tables["05_hourly_summary.csv"].query("scope == 'common_routes'")
    fig,(ax,ax2)=plt.subplots(2,1,figsize=(12,6.7),dpi=150,sharex=True,
                              gridspec_kw={"height_ratios":[2.1,1]})
    for s in sources:
        g=h[h.label_type.eq(s)].set_index("hour").reindex(range(24))
        # Khong noi qua gio khong co mau; an median khi N < 20.
        y=g["ratio_median"].where(g["samples"]>=20)
        ax.plot(range(24),y,marker="o",markersize=4,linewidth=2.2,color=COLORS[s],label=NAMES[s])
        ax2.plot(range(24),g["samples"].fillna(0),marker=".",linewidth=1.4,color=COLORS[s])
    ax.axhline(1,color="#64748b",linestyle="--",linewidth=1,label="Nhãn = OSRM")
    title(ax,"Hệ số thời gian theo giờ — tuyến "+", ".join(common))
    ax.set_ylabel("Median nhãn ETA / OSRM"); ax.legend(ncol=4,loc="upper center",bbox_to_anchor=(.5,-.07),frameon=False,fontsize=8)
    ax2.set_ylabel("Số mẫu"); ax2.set_xlabel("Giờ trong ngày")
    ax2.set_xticks(range(24))
    for a in [ax,ax2]:style(a)
    figs["04_hourly_ratio_common_routes.png"]=finish(fig)

    # 5. So sanh median ETA va OSRM; moi diem la mot cap tuyen/loai nhan.
    r=tables["05_route_source_summary.csv"]
    fig,ax=plt.subplots(figsize=(9.5,5.6),dpi=150)
    for s in sources:
        g=r[r.label_type.eq(s)]
        ax.scatter(g["osrm_time_min"],g["eta_median"],s=70,color=COLORS[s],alpha=.8,label=NAMES[s],edgecolor="white",linewidth=.6)
        # Chi gan nhan mot so tuyen can luu y, tranh chong chu; bang CSV co tat ca.
        if s=="map_estimate":
            annotate = {"R2":(-14,8),"R3":(4,8),"R7":(4,7),"R12":(4,7),"R13":(4,7)}
            for _,row in g.iterrows():
                if row.route_id in annotate:
                    ax.annotate(row.route_id,(row.osrm_time_min,row.eta_median),
                                xytext=annotate[row.route_id],textcoords="offset points",fontsize=9)
    end=max(r.osrm_time_min.max(),r.eta_median.max())*1.05
    ax.plot([0,end],[0,end],color="#64748b",linestyle="--",linewidth=1,label="Nhãn = OSRM")
    ax.set_xlim(0,end);ax.set_ylim(0,end)
    title(ax,"Median nhãn ETA và thời gian tham chiếu OSRM")
    ax.set_xlabel("Thời gian OSRM (phút)");ax.set_ylabel("Median nhãn ETA (phút)")
    ax.legend(loc="upper left",frameon=False);style(ax)
    figs["05_osrm_vs_eta.png"]=finish(fig)
    return figs


def print_eda(d, common, tables):
    print("===== 05. EDA =====")
    print("So dong:",len(d),"| So tuyen:",d.route_id.nunique(),"| Can doi soat:",int(d.needs_review.sum()))
    print("Tuyen co du ca 3 loai nhan:",", ".join(common))
    print("\n===== THONG KE NHAN ETA (PHUT) =====")
    print(d.actual_travel_time.describe().round(2).to_string())
    print("\n===== PHAN BO THEO LOAI NHAN =====")
    source_summary = tables["05_source_summary.csv"].copy()
    numeric_cols = source_summary.select_dtypes(include="number").columns
    source_summary[numeric_cols] = source_summary[numeric_cols].round(3)
    print(source_summary.to_string(index=False))
    daily=tables["05_daily_coverage.csv"]
    cols=[s for s in LABELS if s in daily.columns]
    print("\nSo ngay co du lieu:",int(daily[cols].sum(axis=1).gt(0).sum()),"/",len(daily))
    print("\n===== MEDIAN NHAN / OSRM: CAO DIEM VA CUOI TUAN, CAC TUYEN CHUNG =====")
    print(tables["05_peak_weekend_summary.csv"].query("scope == 'common_routes'").round(3).to_string(index=False))
    print("\n===== PEARSON (CHI MO TA), TOAN BO DU LIEU =====")
    print(tables["05_candidate_correlations.csv"].query("label_type == 'all'").round(4).to_string(index=False))
    print("\nLuu y: eta_ratio chi de EDA, KHONG dung lam feature; nhan la uoc tinh/du bao, khong phai do xe that.")
    print("Khac biet nguon va thoi gian co the gay nhieu; khong ket luan quan he nhan qua.")


if __name__ == "__main__":
    root=Path(__file__).resolve().parents[1]
    output=root/"ml_workshop"/"output"
    validation=pd.read_csv(output/"04_validation_report.csv")
    if validation["status"].eq("FAIL").any():
        raise ValueError("Buoc 04 co FAIL; can sua truoc khi EDA")
    df=pd.read_csv(output/"03_trips_cleaned.csv",low_memory=False)
    review=pd.read_csv(output/"04_qc_review.csv",low_memory=False)
    if not set(review.trip_id).issubset(set(df.trip_id)):
        raise ValueError("ID doi soat khong khop ban sach")
    d, comparable, order, sources, common, tables=build_eda(df,set(review.trip_id))
    print_eda(d,common,tables)
    out=output/"05_eda"
    out.mkdir(parents=True,exist_ok=True)
    for filename,table in tables.items():
        table.to_csv(out/filename,index=False,encoding="utf-8-sig")
        print("Da xuat:",out/filename)
    plt.switch_backend("Agg")
    figs=make_eda_figures(d,comparable,order,sources,common,tables)
    for filename,fig in figs.items():
        fig.savefig(out/filename,bbox_inches="tight",facecolor="white")
        plt.close(fig)
        print("Da xuat:",out/filename)
    print("\nKet thuc EDA: khong thay doi du lieu sach, chua huan luyen.")
