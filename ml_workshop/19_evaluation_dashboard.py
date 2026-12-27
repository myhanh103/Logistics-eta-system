"""19. Put verified research results on the existing model evaluation page.
Only alters model_info API and ModelEvaluationPage JSX; original model/artifacts intact.
Usage: python ml_workshop/19_evaluation_dashboard.py --check|--install|--rollback
"""
from pathlib import Path
from datetime import datetime,timezone
import argparse,hashlib,json,math,os
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"ml_workshop/output"
STATE=OUT/"19_evaluation_dashboard"
RECORD=STATE/"19_install_manifest.json"
BACK=ROOT/"backend/app/api/v1/model_info.py"
FRONT=ROOT/"frontend/src/pages/ModelEvaluationPage.jsx"
NEW=FRONT.with_name("ResearchEvaluation.jsx")
DATA=ROOT/"data/eta_research_report_v19.json"
ANCHOR="export default function ModelEvaluationPage()"
WRAPPER='''
export default function ModelEvaluationPage() {
  const [view,setView]=useResearchViewState("research");
  return <div className="space-y-5">
    <div className="flex flex-wrap gap-2 rounded-lg border bg-card p-3">
      <Button variant={view==="research"?"default":"outline"} onClick={()=>setView("research")}>Nghiên cứu ETA · 13 tuyến</Button>
      <Button variant={view==="legacy"?"default":"outline"} onClick={()=>setView("legacy")}>Model vận hành cũ</Button>
    </div>
    {view==="research"?<ResearchEvaluation/>:<div className="space-y-3"><div className="rounded-lg border border-amber-500/50 bg-amber-500/10 p-3 text-sm">Đánh giá model vận hành web (không phải mô hình ứng viên nghiên cứu).</div><LegacyModelEvaluationPage/></div>}
  </div>
}
'''
API='''
# STEP19: verified research evidence separate from legacy model/metrics
@router.get("/model/research-metrics", tags=["Model"], summary="Danh gia nghien cuu ETA 13 tuyen")
def get_research_metrics():
    path = REPO_ROOT / "data" / "eta_research_report_v19.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(status_code=503, detail="Chua co bao cao nghien cuu. Chay buoc 19.")
'''

def require(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def rel(p):return p.relative_to(ROOT).as_posix()
def readjson(p):return json.loads(p.read_text(encoding="utf-8"))
def jb(x):return json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False).encode("utf-8")
def write(p,b):
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_name(p.name+".step19-tmp")
    require(not tmp.exists(),"Temporary file already exists: "+str(tmp))
    try:tmp.write_bytes(b);os.replace(tmp,p)
    finally:tmp.unlink(missing_ok=True)

def payload():
    s15=OUT/"15_submission_evaluation"
    s16=OUT/"16_final_report"
    m15=readjson(s15/"15_evaluation_manifest.json")
    m16=readjson(s16/"16_report_manifest.json")
    m14=readjson(OUT/"14_model_selection/14_frozen_manifest.json")
    require(m15["stage"]=="SUBMISSION_EVIDENCE_COMPLETE_NEW_HOLDOUT_PENDING" and m15["final_frozen_test"]=="NOT_EVALUATED","Wrong step 15")
    require(not m15["new_predictions"] and not m15["refit"] and m16["stage"]=="SUBMISSION_REPORT_COMPLETE","Invalid report scope")
    require(m14["frozen_at_utc"]==m15["frozen_at_utc"] and m14["historical_rows"]==m15["historical_rows"]==m16["historical_rows"],"Run mismatch")
    require(m15["input_sha256"]["14_model_selection/14_frozen_manifest.json"]==sha((OUT/"14_model_selection/14_frozen_manifest.json").read_bytes()),"Frozen manifest changed")
    require(m16["input_sha256"]["15_submission_evaluation/15_evaluation_manifest.json"]==sha((s15/"15_evaluation_manifest.json").read_bytes()),"Step 16 not generated from current Step 15")
    def checked(folder,m,name):
        f=folder/name
        require(sha(f.read_bytes())==m["output_sha256"][name],"Changed result: "+name)
        return pd.read_csv(f)
    ev=checked(s15,m15,"15_same_validation_comparison.csv")
    registry=checked(s15,m15,"15_model_registry.csv")
    old=checked(s15,m15,"15_historical_test_metrics.csv")
    src=checked(s16,m16,"16_source_summary.csv")
    route=checked(s16,m16,"16_route_quality.csv")
    checks=checked(s15,m15,"15_evaluation_checks.csv")
    require(len(checks)>0 and checks.status.eq("PASS").all(),"Step 15 checks not pass")
    tasks=set(m14["tasks"])
    require(set(src.label_type)==set(registry.label_type)==tasks and src.label_type.is_unique and registry.label_type.is_unique,"Label coverage mismatch")
    require(src.samples.sum()==route.samples.sum()==m15["historical_rows"] and len(route)==13 and route.route_id.is_unique,"Invalid coverage")
    require(set(map(tuple,ev[["protocol","label_type"]].to_numpy()))=={("period",s) for s in tasks}|{("global","map_api_forecast"),("global","map_api_live")} and len(ev)==5,"Validation rows mismatch")
    require(ev.evidence_status.eq("DEVELOPMENT_VALIDATION_NOT_FINAL_TEST").all() and registry.independent_test.eq("NOT_EVALUATED").all(),"Evaluation status invalid")
    for task in tasks:
        require(ev.loc[ev.label_type.eq(task),"selected_model"].eq(m14["tasks"][task]["model"]).all(),"Selected model mismatch")
    old=old[old.label_type.eq("all")]
    require(len(old)==12 and set(old.protocol)=={"period","global"} and old.stage.eq("historical_test").all(),"Historical result mismatch")
    ec=["protocol","label_type","samples","routes","selected_model","pooled_mae_min","selected_mae_min","baseline_mae_min","reduction_pct","selected_rmse_min","selected_bias_min","selected_p90_ae_min","selected_within_5_pct"]
    rc=["label_type","selected_model","fit_rows","routes","training_label_types","independent_test"]
    oc=["protocol","model","samples","mae_min","rmse_min","within_5_pct","within_10_pct"]
    sc=["label_type","samples","routes"]
    for df,cols in [(ev,ec),(registry,rc),(old,oc),(src,sc)]:
        require(df[cols].notna().all().all(),"Missing evidence")
    result=dict(historical_rows=m15["historical_rows"],routes=len(route),review_rows=int(route.review_union.sum()),
        frozen_at_utc=m14["frozen_at_utc"],independent_test="NOT_EVALUATED",measured_vehicle_test="NOT_AVAILABLE",
        validation=ev[ec].to_dict("records"),registry=registry[rc].to_dict("records"),
        historical_test=old[oc].to_dict("records"),sources=src[sc].to_dict("records"))
    print("===== 19. RESEARCH EVALUATION DASHBOARD =====")
    print(f"Historical samples: {result['historical_rows']} | routes: {result['routes']} | review rows: {result['review_rows']}")
    print(ev[["protocol","label_type","samples","selected_model","selected_mae_min"]].round(4).to_string(index=False))
    print("Validation, historical test and frozen status: VERIFIED SEPARATE")
    return result

def prepare(d):
    old={BACK:BACK.read_bytes(),FRONT:FRONT.read_bytes()}
    back=old[BACK].decode("utf-8-sig");front=old[FRONT].decode("utf-8-sig")
    require("def get_model_metrics(" in back and "REPO_ROOT =" in back and "STEP19:" not in back,"Unexpected backend source")
    require(front.count(ANCHOR)==1 and "ResearchEvaluation" not in front,"Unexpected frontend source or already installed")
    require("STEP17_ETA_DEMO_BEGIN" in front and (ROOT/"backend/app/api/v1/eta_demo.py").exists(),"Install Step 17 first, then Step 19.")
    require(not NEW.exists() and not DATA.exists(),"New file exists: stop")
    back=back.rstrip()+"\n\n"+API
    front='import { useState as useResearchViewState } from "react";\nimport ResearchEvaluation from "./ResearchEvaluation";\n'+front.replace(ANCHOR,"function LegacyModelEvaluationPage()").rstrip()+"\n"+WRAPPER
    compile(back,str(BACK),"exec")
    return old,{BACK:back.encode("utf-8"),FRONT:front.encode("utf-8"),NEW:COMPONENT.encode("utf-8"),DATA:jb(d)}

def verified_record():
    r=readjson(RECORD)
    for p,d in r["installed"].items():require(sha((ROOT/p).read_bytes())==d,"Installed file changed: "+p)
    for p,d in r["backup_hash"].items():require(sha((ROOT/p).read_bytes())==d,"Backup changed: "+p)
    return r

def main():
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group(required=True)
    for n in ("check","install","rollback"):g.add_argument("--"+n,action="store_true")
    a=p.parse_args()
    if a.rollback:
        r=verified_record()
        for b,o in r["restore"].items():write(ROOT/o,(ROOT/b).read_bytes())
        for f in r["added"]:(ROOT/f).unlink()
        stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        archive=STATE/"rollback_history"/stamp;archive.mkdir(parents=True)
        for b in r["restore"]:(ROOT/b).rename(archive/Path(b).name)
        RECORD.rename(archive/RECORD.name)
        print("ROLLBACK: PASS. Restart site. To roll back step 17, first roll back step 19.")
        return
    d=payload()
    if RECORD.exists():
        verified_record();print("Already installed; integrity PASS.");return
    old,new=prepare(d)
    if a.check:print("CHECK: PASS. No website changes.");return
    backups={STATE/"backup"/f.name:v for f,v in old.items()}
    require(not any(b.exists() for b in backups),"Backups already exist")
    record=dict(restore={rel(b):rel(o) for b,o in zip(backups,old)},backup_hash={rel(b):sha(v) for b,v in backups.items()},installed={rel(f):sha(v) for f,v in new.items()},added=[rel(f) for f in new if f not in old])
    done=[]
    try:
        for f,v in backups.items():write(f,v)
        for f,v in new.items():write(f,v);done.append(f)
        write(RECORD,jb(record))
    except Exception:
        for f in reversed(done):
            if f in old:write(f,old[f])
            else:f.unlink(missing_ok=True)
        for f in backups:f.unlink(missing_ok=True)
        raise
    print("INSTALL: PASS. Restart website; research is default evaluation tab.")
    print("Legacy model, legacy metrics, Step 17 demo and traffic/GPS unchanged.")

COMPONENT='import { useState } from "react";\nimport { useQuery } from "@tanstack/react-query";\nimport { API_BASE_URL, apiRequest } from "../services/api";\n\nconst labelNames={map_estimate:"Map Estimate",map_api_forecast:"TomTom Forecast",map_api_live:"TomTom Live"};\nconst fmt=(x,n=4)=>x==null?"—":Number(x).toLocaleString("vi-VN",{maximumFractionDigits:n});\nconst modelNames={baseline_osrm:"OSRM",baseline_route_mean:"Trung bình tuyến",rf_basic_direct:"RF Direct (7 feature)",rf_basic_factor:"RF Factor (7 feature)",rf_cyclical_direct:"RF Direct (chu kỳ)",rf_cyclical_factor:"RF Factor (chu kỳ)"};\nfunction Stat({label,value,hint}){return <div className="min-w-0 rounded-xl border bg-card p-4"><div className="text-xs font-medium text-muted-foreground uppercase">{label}</div><div className="my-2 text-2xl font-bold break-words">{value}</div><p className="text-xs text-muted-foreground">{hint}</p></div>}\nfunction Table({head,rows}){return <div className="overflow-x-auto"><table className="w-full text-sm"><thead className="bg-muted"><tr>{head.map(h=><th key={h} className="px-3 py-2 text-left whitespace-nowrap">{h}</th>)}</tr></thead><tbody>{rows.map((row,i)=><tr key={i} className="border-b">{row.map((v,j)=><td key={j} className="px-3 py-2 align-middle whitespace-nowrap">{v}</td>)}</tr>)}</tbody></table></div>}\nexport default function ResearchEvaluation(){\n  const [protocol,setProtocol]=useState("period");\n  const {data:d,error,isFetching,refetch}=useQuery({queryKey:["eta-research-evaluation-v19"],queryFn:()=>apiRequest("/model/research-metrics")});\n  if(!d)return <div className="rounded-xl border bg-card p-6"><h2 className="font-bold">Đánh giá mô hình ETA nghiên cứu</h2><p className={error?"text-destructive":"text-muted-foreground"}>{error?error.message:"Đang nạp kết quả từ bước 15–16..."}</p>{error&&<button className="mt-3 rounded-md border px-3 py-2" onClick={()=>refetch()}>Tải lại</button>}</div>\n  const comparison=d.validation.filter(r=>r.protocol===protocol).sort((a,b)=>Object.keys(labelNames).indexOf(a.label_type)-Object.keys(labelNames).indexOf(b.label_type));\n  const maxMae=Math.max(1,...comparison.flatMap(r=>[r.pooled_mae_min,r.selected_mae_min,r.baseline_mae_min]));\n  const history=d.historical_test.filter(r=>r.protocol===protocol);\n  const controlRows=comparison.reduce((s,r)=>s+r.samples,0);\n  return <div className="space-y-5">\n    <div className="flex flex-wrap items-center justify-between gap-3">\n      <div><p className="text-xs font-semibold uppercase tracking-wide text-primary">Random Forest · Kết quả bước 13–16</p><h1 className="text-2xl font-bold">Đánh giá mô hình ETA – 13 tuyến</h1><p className="text-sm text-muted-foreground">So sánh trên cùng tập validation của từng tác vụ.</p></div>\n      <div className="flex flex-wrap gap-2"><button className="rounded-md border px-3 py-2" onClick={()=>refetch()} disabled={isFetching}>Tải lại</button><a className="rounded-md bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground" href={API_BASE_URL+"/eta-demo"} target="_blank" rel="noopener noreferrer">Mở demo ETA cải tiến</a></div>\n    </div>\n    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">\n      <Stat label="Mẫu lịch sử duy nhất" value={fmt(d.historical_rows,0)} hint="Đã refit các model ứng viên từ dữ liệu lịch sử"/>\n      <Stat label="Tuyến cố định" value={d.routes} hint="Map Estimate: R1–R13; hai tác vụ API: R1–R3"/>\n      <Stat label="Model chuyên biệt" value={d.registry.length} hint="Estimate · Forecast · API Only"/>\n      <Stat label="Kiểm thử độc lập mới" value="Chưa có" hint="Không có nhãn chuyến xe đo thật"/>\n    </div>\n    <div className="rounded-xl border border-amber-500/50 bg-amber-500/10 p-4 text-sm">\n      <b>Phạm vi đánh giá:</b> MAE dưới đây là sai số so với nhãn proxy bản đồ trên tập validation dùng lựa chọn model. Không phải sai số thực tế hoặc kết quả kiểm thử sau khi refit toàn bộ. Các API vận hành và theo dõi GPS vẫn dùng model vận hành cũ.\n    </div>\n    <section className="rounded-xl border bg-card p-4">\n      <h2 className="text-lg font-semibold">Cơ cấu dữ liệu</h2>\n      <div className="mt-3 grid gap-3 sm:grid-cols-3">{d.sources.map((r,i)=><div className="space-y-2" key={r.label_type}><div className="flex justify-between gap-2 text-sm"><b>{labelNames[r.label_type]}</b><span>{fmt(r.samples,0)}</span></div><div className="h-2 rounded-full bg-muted"><div className={"h-2 rounded-full "+["bg-blue-600","bg-teal-600","bg-orange-500"][i]} style={{width:(100*r.samples/d.historical_rows)+"%"}}/></div><div className="text-xs text-muted-foreground">{r.routes} tuyến · {fmt(100*r.samples/d.historical_rows,1)}%</div></div>)}</div>\n      <p className="mt-3 text-sm text-muted-foreground">{fmt(d.review_rows,0)} mẫu có cờ cần đối soát (không mặc định là sai). Không xóa mẫu để làm giảm MAE.</p>\n    </section>\n    <div className="flex flex-wrap items-center gap-2"><span className="text-sm font-medium">Giao thức đánh giá:</span>{["period","global"].map(p=><button key={p} onClick={()=>setProtocol(p)} className={"rounded-md px-3 py-2 text-sm border "+(protocol===p?"bg-primary text-primary-foreground":"bg-card")}>{p==="period"?"Period · theo giai đoạn":"Global · theo thời gian toàn cục"}</button>)}</div>\n    <section className="rounded-xl border bg-card p-4">\n      <h2 className="text-lg font-semibold">So sánh MAE trên validation (phút)</h2><p className="mt-1 text-sm text-muted-foreground">{fmt(controlRows,0)} mẫu validation trong giao thức đang chọn. Không cộng hai giao thức hoặc đổi tập mẫu khi so sánh.</p>\n      {protocol==="global"&&<p className="mt-2 text-sm text-amber-700 dark:text-amber-300">Global không có validation Map Estimate.</p>}\n      <div className="mt-4 grid gap-4 lg:grid-cols-3">{comparison.map(r=><div key={r.label_type} className="space-y-2 rounded-lg border p-3">\n        <div className="font-semibold">{labelNames[r.label_type]}</div><div className="text-xs text-muted-foreground">{fmt(r.samples,0)} mẫu · {r.routes} tuyến</div>\n        {[["RF gộp",r.pooled_mae_min,"bg-slate-400"],["Baseline tốt nhất",r.baseline_mae_min,"bg-amber-500"],["RF được chọn",r.selected_mae_min,"bg-emerald-600"]].map(([name,v,color])=><div key={name}><div className="flex justify-between gap-1 text-sm"><span>{name}</span><b>{fmt(v)}</b></div><div className="h-2.5 rounded-full bg-muted"><div className={"h-2.5 rounded-full "+color} style={{width:(100*v/maxMae)+"%"}}/></div></div>)}\n        <div className="text-sm font-semibold text-emerald-700 dark:text-emerald-400">Giảm {fmt(r.reduction_pct,2)}% so với RF gộp</div>\n      </div>)}</div>\n      <div className="mt-5"><Table head={["Nguồn nhãn","Model chọn","Số mẫu","MAE (phút)","RMSE (phút)","Bias (phút)","P90 AE","Sai số ≤5 phút"]} rows={comparison.map(r=>[labelNames[r.label_type],r.selected_model,fmt(r.samples,0),fmt(r.selected_mae_min),fmt(r.selected_rmse_min),fmt(r.selected_bias_min),fmt(r.selected_p90_ae_min),fmt(r.selected_within_5_pct,2)+"%"])}/></div>\n    </section>\n    <section className="rounded-xl border bg-card p-4">\n      <h2 className="text-lg font-semibold">Mô hình ứng viên đã đóng băng</h2><p className="mt-1 text-sm text-muted-foreground">Mô hình API Only sử dụng Forecast và Live; không cộng các lượng mẫu fit để ra tổng số mẫu duy nhất. Demo tuyến cố định, không thay model vận hành.</p>\n      <div className="mt-3"><Table head={["Tác vụ","Model","Mẫu fit","Số tuyến","Nguồn huấn luyện","Test mới"]} rows={d.registry.map(r=>[labelNames[r.label_type],r.selected_model,fmt(r.fit_rows,0),r.routes,r.training_label_types.split(";").map(k=>labelNames[k]||k).join(" + "),"Chưa đánh giá"])}/></div>\n      <p className="mt-3 text-xs text-muted-foreground">Đóng băng: {d.frozen_at_utc}</p>\n    </section>\n    <section className="rounded-xl border bg-card p-4">\n      <h2 className="text-lg font-semibold">Kiểm thử lịch sử (bước 09, trước cải tiến)</h2><p className="mt-1 text-sm text-muted-foreground">Bảng riêng cho cùng giao thức {protocol}. Không dùng các kết quả này làm MAE kiểm thử của mô hình đóng băng và không so sánh trực tiếp với validation bên trên.</p>\n      <div className="mt-3"><Table head={["Model","Số mẫu","MAE (phút)","RMSE (phút)","Sai số ≤5 phút","Sai số ≤10 phút"]} rows={history.map(r=>[modelNames[r.model]||r.model,fmt(r.samples,0),fmt(r.mae_min),fmt(r.rmse_min),fmt(r.within_5_pct,2)+"%",fmt(r.within_10_pct,2)+"%"])}/></div>\n    </section>\n  </div>\n}\n'

if __name__=="__main__": main()
