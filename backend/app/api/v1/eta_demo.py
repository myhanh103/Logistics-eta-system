"""Demo-only fixed-route ETA API and page. Never called by legacy dispatch APIs."""
from functools import lru_cache
from pathlib import Path
from datetime import datetime, timezone, timedelta
import hashlib
import json
import math
import logging

import joblib
import pandas as pd
import sklearn
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

router = APIRouter(tags=["ETA demo (frozen candidates)"])
ROOT = Path(__file__).resolve().parents[4]
ART = ROOT / "eta_model" / "models" / "eta_demo_v17"
VN = timezone(timedelta(hours=7))
TASKS = {"map_estimate": "estimate_only", "map_api_forecast": "forecast_only", "map_api_live": "api_only"}
FEATURES = ["route_id", "osrm_distance_km", "osrm_time_min", "hour", "day_of_week", "is_peak", "is_weekend"]
NOTICE = "Nhãn proxy bản đồ, chưa kiểm thử độc lập sau đóng băng; không phải ETA đo xe thật."
LOG = logging.getLogger(__name__)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@lru_cache(maxsize=1)
def load_demo():
    """Trust only the exact locally frozen files checked at installation."""
    manifest = json.loads((ART / "demo_manifest.json").read_text(encoding="utf-8"))
    if manifest["sklearn"] != sklearn.__version__ or manifest["features"] != FEATURES:
        raise ValueError("Version or feature mismatch")
    for file, digest in manifest["artifact_sha256"].items():
        if sha(ART / file) != digest:
            raise ValueError("Artifact changed: " + file)
    ref = pd.read_csv(ART / "14_frozen_route_reference.csv", keep_default_na=False)
    ev = pd.read_csv(ART / "15_same_validation_comparison.csv")
    if not ref.route_id.is_unique:
        raise ValueError("Duplicate routes")
    models = {}
    for task, name in TASKS.items():
        model = joblib.load(ART / (name + ".joblib"))
        if list(model.feature_names_in_) != FEATURES:
            raise ValueError("Incorrect model schema")
        models[task] = model
    return manifest, ref.set_index("route_id"), ev, models


def ready():
    try:
        return load_demo()
    except Exception as exc:
        LOG.exception("Step 17 artifacts not ready")
        raise HTTPException(status_code=503, detail="Model demo chưa sẵn sàng. Kiểm tra log backend và bước 17.") from exc


@router.get("/eta-demo/registry")
def demo_registry():
    m, refs, ev, _ = ready()
    return {
        "mode": "EXPERIMENTAL_DEMO_ONLY",
        "historical_rows": m["historical_rows"],
        "frozen_at_utc": m["frozen_at_utc"],
        "independent_test": "NOT_EVALUATED",
        "measured_vehicle_test": "NOT_AVAILABLE",
        "notice": NOTICE,
        "tasks": m["tasks"],
        "routes": [
            dict(route_id=rid, route_name=str(r.route_name), osrm_distance_km=float(r.osrm_distance_km),
                 osrm_time_min=float(r.osrm_time_min), route_match=str(r.osrm_route_match_status),
                 geometry_verified=str(r.geometry_verified))
            for rid, r in refs.iterrows()
        ],
        "validation": ev[["protocol", "label_type", "samples", "selected_model", "pooled_mae_min",
                          "selected_mae_min", "baseline_mae_min", "reduction_pct"]].to_dict(orient="records"),
    }


class DemoRequest(BaseModel):
    route_id: str
    label_type: str
    departure_time: datetime


@router.post("/eta-demo/predict")
def demo_predict(payload: DemoRequest):
    m, refs, _, models = ready()
    task = payload.label_type
    rid = payload.route_id.strip().upper()
    if task not in TASKS:
        raise HTTPException(status_code=422, detail="Chọn một tác vụ dự báo có hỗ trợ.")
    if rid not in m["tasks"][task]["supported_routes"] or rid not in refs.index:
        raise HTTPException(status_code=422, detail="Mô hình này chưa hỗ trợ tuyến đã chọn. Không tự chuyển sang model khác.")
    dt = payload.departure_time
    dt = dt.replace(tzinfo=VN) if dt.tzinfo is None else dt.astimezone(VN)
    r = refs.loc[rid]
    hour, weekday = dt.hour, dt.weekday()
    duration, distance = float(r.osrm_time_min), float(r.osrm_distance_km)
    if not all(math.isfinite(v) and v > 0 for v in [duration, distance]):
        raise HTTPException(status_code=503, detail="Tham chiếu OSRM không hợp lệ.")
    X = pd.DataFrame([dict(route_id=rid, osrm_distance_km=distance, osrm_time_min=duration,
                           hour=hour, day_of_week=weekday, is_peak=int(hour in {7,8,9,15,16,17,18,19}),
                           is_weekend=int(weekday >= 5))], columns=FEATURES)
    try:
        factor = float(models[task].predict(X)[0])
        eta = duration * factor
        if not math.isfinite(eta) or eta <= 0:
            raise ValueError("Invalid ETA")
    except Exception as exc:
        LOG.exception("Demo prediction failed")
        raise HTTPException(status_code=503, detail="Không dự báo được. Không tự tạo kết quả.") from exc
    return dict(route_id=rid, route_name=str(r.route_name), label_type=task,
                model=TASKS[task], departure_time_local=dt.isoformat(), hour=hour,
                day_of_week=weekday, is_peak=int(hour in {7,8,9,15,16,17,18,19}), 
                osrm_distance_km=distance, osrm_time_min=duration, predicted_factor=round(factor, 5),
                predicted_eta_min=round(eta, 3), route_match=str(r.osrm_route_match_status),
                geometry_verified=str(r.geometry_verified), prediction_source="frozen_rf_proxy_demo",
                independent_test="NOT_EVALUATED", notice=NOTICE)


@router.get("/eta-demo", response_class=HTMLResponse, include_in_schema=False)
def eta_demo_page():
    return PAGE


PAGE = r"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ETA 13 tuyến – Demo mô hình cải tiến</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f7fb;color:#182339;font:15px/1.6 system-ui,Segoe UI,sans-serif}
header{background:#152944;color:white;padding:28px 6vw}header a{color:#b9d9f9;text-decoration:none}header h1{margin:6px 0 0;font-size:28px}
main{max-width:1150px;margin:auto;padding:24px 20px 50px}.intro{background:#fff4da;border:1px solid #eacb83;padding:12px 16px;border-radius:9px;color:#674b16;margin:0 0 20px}
.layout{display:grid;grid-template-columns:1fr 1fr;gap:18px}.card{background:white;border:1px solid #dce3ed;border-radius:12px;padding:20px;margin-bottom:18px;min-width:0}
h2{font-size:19px;margin:0 0 12px}label{display:block;font-weight:600;margin-top:10px}select,input,button{width:100%;font:inherit;padding:10px;border-radius:7px;border:1px solid #b8c6d6;background:white;color:#182339;margin:4px 0}
button{background:#177465;border:0;color:white;font-weight:650;cursor:pointer;margin-top:16px}button:disabled{opacity:.55;cursor:wait}
.muted{font-size:13px;color:#54657b}.num{font-size:36px;font-weight:700;color:#177465;line-height:1.4}
.metrics{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:12px 0}.metric{background:#f1f5f8;border-radius:8px;padding:10px}.metric b{display:block;font-size:20px}.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px;white-space:nowrap}th,td{border-bottom:1px solid #e1e7ef;padding:9px;text-align:left}th{background:#f0f4f8}td:last-child{font-weight:650;color:#177465}
#error{color:#b42318;white-space:pre-wrap}#status{font-size:13px;color:#53657d}.formula{font-weight:600;color:#334155}
@media(max-width:760px){.layout{grid-template-columns:1fr}main{padding:16px}.card{padding:15px}header h1{font-size:24px}}
</style></head><body>
<header><a href="/">← Website Logistics ETA</a><h1>Dự báo ETA – mô hình cải tiến</h1><div>13 tuyến cố định · Random Forest · dữ liệu lịch sử</div></header>
<main>
<div class="intro"><b>Chế độ demo nghiên cứu.</b> Dự đoán nhãn thời gian từ bản đồ, không phải thời gian đo bằng xe thật. Model đã đóng băng nhưng chưa có test độc lập mới. Không truy vấn TomTom/OSRM trực tiếp và không thay model vận hành.</div>
<p id="status" role="status">Đang nạp model...</p>
<div class="layout">
<section class="card"><h2>1. Chọn tác vụ và tuyến</h2>
<form id="form">
<label for="task">Loại nhãn cần dự đoán</label><select id="task" required><option value="map_estimate">Map Estimate (13 tuyến)</option><option value="map_api_forecast">TomTom Forecast (R1–R3)</option><option value="map_api_live">TomTom Live proxy (R1–R3)</option></select>
<label for="route">Tuyến cố định</label><select id="route" required></select>
<label for="departure">Giờ khởi hành (UTC+7)</label><input type="datetime-local" id="departure" required>
<div class="muted" id="scope"></div><button type="submit" id="run" disabled>Dự báo ETA</button></form>
<p id="error" role="alert"></p></section>
<section class="card"><h2>2. Kết quả dự báo</h2><p class="muted" id="empty">Chọn tuyến và bấm Dự báo ETA.</p>
<div id="output" hidden><div class="num"><span id="eta"></span> phút</div><div class="muted">ETA dự đoán theo nhãn bản đồ</div>
<div id="chosen" style="font-weight:600;margin-top:8px"></div>
<div class="metrics"><div class="metric">OSRM lưu trữ<b id="osrm"></b></div><div class="metric">Hệ số dự đoán<b id="factor"></b></div><div class="metric">Khoảng cách OSRM<b id="distance"></b></div><div class="metric">Khung giờ<b id="peak"></b></div></div>
<p class="formula">ETA = thời gian tham chiếu OSRM × hệ số RF</p><p class="muted" id="detail"></p>
<p class="muted" id="geometry"></p></div></section>
</div>
<section class="card"><h2>3. Minh chứng cải tiến trên validation</h2><p class="muted">Các hàng sau là kết quả lưu từ bước 13/14/15 trên cùng validation IDs trong từng tác vụ. Period và Global có tập mẫu khác nhau; không cộng gộp. Số liệu không phải MAE kiểm thử mới của model vừa dự báo.</p>
<div class="scroll"><table><thead><tr><th>Giao thức</th><th>Nhãn</th><th>Số mẫu</th><th>RF gộp (phút)</th><th>RF chọn (phút)</th><th>Baseline tốt nhất (phút)</th><th>Giảm MAE</th></tr></thead><tbody id="validation"></tbody></table></div></section>
</main>
<script>
const $=id=>document.getElementById(id); let registry=null;
const base=location.pathname.replace(/\/$/,"");
const names={map_estimate:"Map Estimate",map_api_forecast:"TomTom Forecast",map_api_live:"TomTom Live"};
const fmt=(v,d=3)=>Number(v).toLocaleString("vi-VN",{maximumFractionDigits:d});
async function api(path, options){const res=await fetch(base+path, options);const data=await res.json();if(!res.ok)throw Error(typeof data.detail==="string"?data.detail:"Yêu cầu không hợp lệ");return data}
function clearOutput(){$("output").hidden=true;$("empty").hidden=false;$("error").textContent=""}
function changeTask(){
  if(!registry)return;
  const t=registry.tasks[$("task").value],previous=$("route").value;
  $("route").replaceChildren();
  for(const r of registry.routes.filter(r=>t.supported_routes.includes(r.route_id))){
    const o=new Option(r.route_id+" – "+r.route_name,r.route_id);$("route").add(o)
  }
  if(t.supported_routes.includes(previous)) $("route").value=previous;
  $("scope").textContent="Model: "+t.model+" · "+t.supported_routes.length+" tuyến. Chọn tác vụ trước khi dự báo.";
  clearOutput()
}
$("departure").value=new Date(Date.now()+7*3600000).toISOString().slice(0,16);
$("task").addEventListener("change",changeTask);
$("route").addEventListener("change",clearOutput);
$("departure").addEventListener("change",clearOutput);
$("form").addEventListener("submit",async e=>{
  e.preventDefault();clearOutput();const controls=[$("task"),$("route"),$("departure"),$("run")];controls.forEach(c=>c.disabled=true);
  try{
    const result=await api("/predict",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({route_id:$("route").value,label_type:$("task").value,departure_time:$("departure").value+":00+07:00"})});
    $("eta").textContent=fmt(result.predicted_eta_min);$("chosen").textContent=result.route_id+" – "+result.route_name;
    $("osrm").textContent=fmt(result.osrm_time_min,2)+" phút";$("factor").textContent=fmt(result.predicted_factor,5);
    $("distance").textContent=fmt(result.osrm_distance_km,2)+" km";$("peak").textContent=result.is_peak?"Cao điểm":"Ngoài cao điểm";
    $("detail").textContent="Model "+result.model+" · "+result.departure_time_local+" · "+names[result.label_type];
    $("geometry").textContent="Tham chiếu tuyến: "+result.route_match+". Chưa có bằng chứng xác minh đầy đủ hình học tuyến. Đây là suy luận trên tham chiếu đã lưu.";
    $("empty").hidden=true;$("output").hidden=false;
  }catch(e){$("error").textContent=e.message}finally{controls.forEach(c=>c.disabled=false)}
});
(async()=>{try{
  registry=await api("/registry");changeTask();$("run").disabled=false;
  $("status").textContent=fmt(registry.historical_rows,0)+" nhãn lịch sử · "+registry.routes.length+" tuyến · Đóng băng "+registry.frozen_at_utc+" · Test mới: chưa đánh giá";
  for(const r of registry.validation){
    const tr=document.createElement("tr");
    for(const v of [r.protocol,names[r.label_type],r.samples,fmt(r.pooled_mae_min,4),fmt(r.selected_mae_min,4),fmt(r.baseline_mae_min,4),fmt(r.reduction_pct,2)+"%"]){
      const td=document.createElement("td");td.textContent=String(v);tr.appendChild(td)
    }$("validation").appendChild(tr)
  }
}catch(e){$("status").textContent="Không nạp được model demo";$("error").textContent=e.message}})();
</script>
</body></html>"""
