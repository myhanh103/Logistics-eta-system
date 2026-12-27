"""18. Add historical route-level traffic view for R1–R13; segment view unchanged.
Usage: python ml_workshop/18_traffic_dashboard.py --check|--install|--rollback
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse, hashlib, json, math, os
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"ml_workshop"/"output"
STATE=OUT/"18_traffic_dashboard"
RECORD=STATE/"18_install_manifest.json"
BACK=ROOT/"backend/app/api/v1/endpoints.py"
FRONT=ROOT/"frontend/src/pages/TrafficDashboard.jsx"
NEW=FRONT.with_name("RouteTrafficHistory.jsx")
DATA=ROOT/"data/route_traffic_history_v18.json"
ANCHOR="export default function TrafficDashboard({ trafficFilter })"
WRAPPER='''
export default function TrafficDashboard({ trafficFilter }) {
  const [view,setView]=useState("route");
  return <div className="space-y-5">
    <div className="flex flex-wrap gap-2 rounded-lg border bg-card p-3">
      <Button variant={view==="route"?"default":"outline"} onClick={()=>setView("route")}>Lịch sử cấp tuyến (R1–R13)</Button>
      <Button variant={view==="segment"?"default":"outline"} onClick={()=>setView("segment")}>Cấp đoạn đường (R1–R3)</Button>
    </div>
    {view==="route"?<RouteTrafficHistory trafficFilter={trafficFilter}/>:<SegmentTrafficDashboard trafficFilter={trafficFilter}/>}
  </div>
}
'''
API='''
# STEP18: historical route proxies, separate from segment observations
@router.get("/traffic/route-history", summary="Thong ke lich su cap tuyen R1-R13 (proxy)")
def get_traffic_route_history():
    import json
    path = DATA_DIR / "route_traffic_history_v18.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(status_code=503, detail="Chua co thong ke tuyen. Chay buoc 18.")
'''

def require(ok,msg):
    if not ok: raise RuntimeError(msg)
def sha(data):return hashlib.sha256(data).hexdigest()
def rel(p):return p.relative_to(ROOT).as_posix()
def load(p):return json.loads(p.read_text(encoding="utf-8"))
def jb(x):return json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False).encode("utf-8")
def write(p,b):
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_name(p.name+".step18-tmp")
    require(not tmp.exists(),"Existing temporary file: "+str(tmp))
    try:
        tmp.write_bytes(b);os.replace(tmp,p)
    finally:
        tmp.unlink(missing_ok=True)

def build_data():
    m=load(OUT/"14_model_selection/14_frozen_manifest.json")
    hashes={str(k).replace("\\","/"):v for k,v in m["input_sha256"].items()}
    def verified(path):
        require(sha((OUT/path).read_bytes())==hashes[path],"Changed input: "+path)
        return pd.read_csv(OUT/path,low_memory=False)
    f=verified("06_model_features.csv")
    q=verified("11_route_quality_review/11_row_quality_flags.csv")
    rr=verified("11_route_quality_review/11_route_registry.csv")
    expected={f"R{i}" for i in range(1,14)}
    require(len(f)==m["historical_rows"] and f.trip_id.is_unique and q.trip_id.is_unique and set(f.trip_id)==set(q.trip_id),"Trip ID mismatch")
    require(set(f.route_id)==set(rr.route_id)==expected and rr.route_id.is_unique,"Expected 13 unique routes")
    q=q[["trip_id","review_union"]].copy()
    q["review_union"]=q.review_union.astype(str).str.strip().str.lower().map({"true":1,"false":0,"1":1,"0":0,"1.0":1,"0.0":0})
    require(q.review_union.notna().all(),"Unknown review flag")
    f=f.merge(q,on="trip_id",validate="one_to_one")
    for col in ["osrm_distance_km","target_eta_min","hour"]:
        f[col]=pd.to_numeric(f[col],errors="raise")
        require(f[col].map(math.isfinite).all(),"Nonfinite "+col)
    require(f.osrm_distance_km.gt(0).all() and f.target_eta_min.gt(0).all() and f.hour.between(0,23).all() and (f.hour%1==0).all(),"Invalid reference values")
    def slot(h):
        if h<=5:return "dem"
        if h==6:return "sang_som"
        if h<=9:return "cao_diem_sang"
        if h<=14:return "trua"
        if h<=19:return "cao_diem_chieu"
        return "toi"
    f["time_slot"]=f.hour.map(slot)
    f["speed_proxy_kmh"]=60*f.osrm_distance_km/f.target_eta_min
    require(f.speed_proxy_kmh.map(math.isfinite).all(),"Invalid speed proxy")
    require(set(f.label_type)=={"map_estimate","map_api_forecast","map_api_live"},"Unexpected labels")
    require(set(f.loc[f.label_type.ne("map_estimate"),"route_id"])=={"R1","R2","R3"},"Unexpected API coverage")
    groups=f.groupby(["route_id","label_type","time_slot"],as_index=False).agg(
        samples=("trip_id","size"),eta_mean_min=("target_eta_min","mean"),
        speed_proxy_mean_kmh=("speed_proxy_kmh","mean"),
        speed_proxy_min_kmh=("speed_proxy_kmh","min"),speed_proxy_max_kmh=("speed_proxy_kmh","max"),
        review_rows=("review_union","sum"))
    groups=groups.merge(rr[["route_id","route_name"]],on="route_id",validate="many_to_one")
    groups["order"]=groups.route_id.str[1:].astype(int)
    groups=groups.sort_values(["order","label_type","time_slot"]).drop(columns="order")
    require(groups.samples.sum()==len(f) and groups.review_rows.sum()==q.review_union.sum(),"Summary counts mismatch")
    groups=groups.round(4)
    routes=rr.sort_values("route_id",key=lambda s:s.str[1:].astype(int))[["route_id","route_name"]].to_dict("records")
    payload=dict(source="HISTORICAL_MAP_PROXY_OSRM_DISTANCE",total_samples=len(f),routes=routes,rows=groups.to_dict("records"),
                 frozen_at_utc=m["frozen_at_utc"],measured_vehicle_data=False,
                 formula="osrm_distance_km * 60 / target_eta_min",geometry_verified=False)
    print("===== 18. TRAFFIC DASHBOARD =====")
    print(f"Historical samples: {len(f)} | routes: {len(routes)} | grouped rows: {len(groups)}")
    print(f.groupby("label_type").agg(samples=("trip_id","size"),routes=("route_id","nunique")).to_string())
    print("Review rows:",int(q.review_union.sum()))
    print("Proxy route-level data ONLY; old segment files unchanged.")
    return payload,groups

def prepare(payload):
    old={BACK:BACK.read_bytes(),FRONT:FRONT.read_bytes()}
    back=old[BACK].decode("utf-8-sig")
    front=old[FRONT].decode("utf-8-sig")
    require('def get_traffic_summary(' in back and 'DATA_DIR =' in back and 'STEP18:' not in back,"Backend source changed: stop")
    require(front.count(ANCHOR)==1 and "RouteTrafficHistory" not in front,"Frontend source differs or already installed: stop")
    require(not NEW.exists() and not DATA.exists(),"New file already exists: stop")
    back=back.rstrip()+"\n\n"+API
    front='import RouteTrafficHistory from "./RouteTrafficHistory";\n'+front.replace(ANCHOR,"function SegmentTrafficDashboard({ trafficFilter })").rstrip()+"\n"+WRAPPER
    compile(back,str(BACK),"exec")
    return old,{BACK:back.encode("utf-8"),FRONT:front.encode("utf-8"),NEW:COMPONENT.encode("utf-8"),DATA:jb(payload)}

def verify_record():
    r=load(RECORD)
    for p,d in r["installed"].items():require(sha((ROOT/p).read_bytes())==d,"Installed file changed: "+p)
    for p,d in r["backup_hash"].items():require(sha((ROOT/p).read_bytes())==d,"Backup changed: "+p)
    return r

def main():
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group(required=True)
    for name in ("check","install","rollback"):g.add_argument("--"+name,action="store_true")
    a=p.parse_args()
    if a.rollback:
        r=verify_record()
        for b,o in r["restore"].items():write(ROOT/o,(ROOT/b).read_bytes())
        for file in r["added"]:(ROOT/file).unlink()
        stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        archive=STATE/"rollback_history"/stamp;archive.mkdir(parents=True)
        for b in r["restore"]: (ROOT/b).rename(archive/Path(b).name)
        RECORD.rename(archive/RECORD.name)
        print("ROLLBACK: PASS. Restart/rebuild website.");return
    payload,groups=build_data()
    if RECORD.exists():
        verify_record();print("Already installed; integrity PASS.");return
    old,new=prepare(payload)
    if a.check:
        print("CHECK: PASS. No files changed.");return
    backups={STATE/"backup"/f.name:v for f,v in old.items()}
    require(not any(b.exists() for b in backups),"Backups already exist; stop")
    record=dict(restore={rel(b):rel(o) for b,o in zip(backups,old)},
                backup_hash={rel(b):sha(v) for b,v in backups.items()},
                installed={rel(f):sha(v) for f,v in new.items()},
                added=[rel(f) for f in new if f not in old])
    done=[]
    try:
        for f,v in backups.items():write(f,v)
        for f,v in new.items():write(f,v);done.append(f)
        groups.to_csv(STATE/"18_route_history_summary.csv",index=False,encoding="utf-8-sig")
        write(RECORD,jb(record))
    except Exception:
        for f in reversed(done):
            if f in old:write(f,old[f])
            else:f.unlink(missing_ok=True)
        for f in backups:f.unlink(missing_ok=True)
        raise
    print("INSTALL: PASS. Restart with start.ps1.")
    print("Traffic page: default R1-R13 history, separate R1-R3 segment tab.")
    print("Legacy ETA models, GPS tracking, and original datasets unchanged.")


COMPONENT='import { useEffect, useState } from "react";\nimport { useQuery } from "@tanstack/react-query";\nimport { apiRequest } from "../services/api";\n\nconst labels={map_estimate:"Map Estimate",map_api_forecast:"TomTom Forecast",map_api_live:"TomTom Live"};\nconst slots={dem:"Đêm (00–05h)",sang_som:"Sáng sớm (06h)",cao_diem_sang:"Cao điểm sáng (07–09h)",trua:"Trưa (10–14h)",cao_diem_chieu:"Cao điểm chiều (15–19h)",toi:"Tối (20–23h)"};\nconst fmt=(v,n=2)=>Number(v).toLocaleString("vi-VN",{maximumFractionDigits:n});\n\nexport default function RouteTrafficHistory({trafficFilter}) {\n  const [route,setRoute]=useState(trafficFilter?.route||"all");\n  const [slot,setSlot]=useState(trafficFilter?.slot||"all");\n  const [source,setSource]=useState("all");\n  useEffect(()=>{setRoute(trafficFilter?.route||"all");setSlot(trafficFilter?.slot||"all")},[trafficFilter?.route,trafficFilter?.slot,trafficFilter?.ts]);\n  const {data,error,isFetching,refetch}=useQuery({queryKey:["traffic-history-13"],queryFn:()=>apiRequest("/traffic/route-history")});\n  const routes=data?.routes||[];\n  const rows=(data?.rows||[]).filter(r=>(route==="all"||r.route_id===route)&&(source==="all"||r.label_type===source)&&(slot==="all"||r.time_slot===slot));\n  const n=rows.reduce((s,r)=>s+r.samples,0);\n  const review=rows.reduce((s,r)=>s+r.review_rows,0);\n  function exportCsv(){\n    const keys=["route_id","route_name","label_type","time_slot","samples","speed_proxy_mean_kmh","speed_proxy_min_kmh","speed_proxy_max_kmh","eta_mean_min","review_rows"];\n    const esc=v=>\'"\'+String(v??"").replaceAll(\'"\',\'""\')+\'"\';\n    const body=[keys.join(","),...rows.map(r=>keys.map(k=>esc(r[k])).join(","))].join("\\n");\n    const url=URL.createObjectURL(new Blob(["\\uFEFF"+body],{type:"text/csv;charset=utf-8"}));\n    const a=document.createElement("a");a.href=url;a.download="route-history-proxy.csv";a.click();URL.revokeObjectURL(url);\n  }\n  return <div className="space-y-5">\n    <div className="flex flex-wrap items-center justify-between gap-3">\n      <div><h2 className="text-2xl font-bold">Giao thông theo tuyến · R1–R13</h2><p className="text-sm text-muted-foreground">Tổng hợp lịch sử theo tuyến, nguồn nhãn và khung giờ.</p></div>\n      <div className="flex gap-2"><button className="rounded-md border px-3 py-2" onClick={()=>refetch()} disabled={isFetching}>Làm mới</button><button className="rounded-md border px-3 py-2" onClick={exportCsv} disabled={!rows.length}>Xuất CSV</button></div>\n    </div>\n    <div className="rounded-lg border border-amber-500/50 bg-amber-500/10 p-3 text-sm"><b>Chỉ số tham chiếu lịch sử, không phải đo giao thông trực tiếp.</b> Tốc độ proxy = khoảng cách OSRM × 60 / ETA nhãn bản đồ. Không suy ra tốc độ từng đoạn đường hoặc tình trạng giao thông hiện tại. R4–R13 chỉ có Map Estimate; hình học tuyến chưa xác minh đầy đủ.</div>\n    <div className="flex flex-wrap gap-3 rounded-lg border bg-card p-4">\n      <label className="flex flex-col gap-1 text-sm font-medium">Mã tuyến<select className="rounded-md border bg-background p-2" value={route} onChange={e=>setRoute(e.target.value)}><option value="all">Tất cả tuyến</option>{routes.map(r=><option key={r.route_id} value={r.route_id}>{r.route_id} – {r.route_name}</option>)}</select></label>\n      <label className="flex flex-col gap-1 text-sm font-medium">Nguồn nhãn<select className="rounded-md border bg-background p-2" value={source} onChange={e=>setSource(e.target.value)}><option value="all">Tất cả (tách từng nguồn)</option>{Object.entries(labels).map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>\n      <label className="flex flex-col gap-1 text-sm font-medium">Khung giờ<select className="rounded-md border bg-background p-2" value={slot} onChange={e=>setSlot(e.target.value)}><option value="all">Tất cả khung giờ</option>{Object.entries(slots).map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>\n    </div>\n    {error&&<p role="alert" className="text-destructive">Không tải được thống kê tuyến: {error.message}</p>}\n    {isFetching&&<p className="text-muted-foreground">Đang tải...</p>}\n    {data&&<><div className="grid gap-3 sm:grid-cols-3">\n      <div className="rounded-lg border bg-card p-4"><div className="text-sm text-muted-foreground">Tuyến có mẫu trong bộ lọc</div><b className="text-2xl">{new Set(rows.map(r=>r.route_id)).size} / {routes.length}</b></div>\n      <div className="rounded-lg border bg-card p-4"><div className="text-sm text-muted-foreground">Mẫu nhãn lịch sử</div><b className="text-2xl">{fmt(n,0)}</b><div className="text-xs text-muted-foreground">Toàn bộ: {fmt(data.total_samples,0)}</div></div>\n      <div className="rounded-lg border bg-card p-4"><div className="text-sm text-muted-foreground">Mẫu cần đối soát</div><b className="text-2xl">{fmt(review,0)}</b></div>\n    </div>\n    <div className="rounded-lg border bg-card p-4"><h3 className="mb-3 font-semibold">Tốc độ proxy theo tuyến và khung giờ</h3>\n    {!rows.length?<p className="text-sm text-muted-foreground">Không có dữ liệu cho bộ lọc này. Không tự tạo dữ liệu cho tuyến hoặc nguồn thiếu.</p>:<div className="overflow-x-auto"><table className="w-full text-sm"><thead className="bg-muted"><tr>{["Tuyến","Nguồn nhãn","Khung giờ","ETA TB (phút)","Tốc độ proxy TB (km/h)","Min–Max (km/h)","Số mẫu","Cần đối soát"].map(h=><th className="p-2 text-left whitespace-nowrap" key={h}>{h}</th>)}</tr></thead><tbody>{rows.map(r=><tr key={r.route_id+"_"+r.label_type+"_"+r.time_slot} className="border-b"><td className="p-2 min-w-48"><b>{r.route_id}</b><div className="text-xs text-muted-foreground">{r.route_name}</div></td><td className="p-2 whitespace-nowrap">{labels[r.label_type]}</td><td className="p-2 whitespace-nowrap">{slots[r.time_slot]}</td><td className="p-2 tabular-nums">{fmt(r.eta_mean_min)}</td><td className="p-2 tabular-nums">{fmt(r.speed_proxy_mean_kmh)}</td><td className="p-2 whitespace-nowrap">{fmt(r.speed_proxy_min_kmh)}–{fmt(r.speed_proxy_max_kmh)}</td><td className="p-2">{fmt(r.samples,0)}</td><td className="p-2">{fmt(r.review_rows,0)}</td></tr>)}</tbody></table></div>}</div></>}\n  </div>\n}\n'

if __name__=="__main__": main()
