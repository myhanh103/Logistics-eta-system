"""Step 17 – integrate the frozen source-specific Random Forest demo.

Usage from repo root:
    python ml_workshop/17_demo_integration.py --check
    python ml_workshop/17_demo_integration.py --install
    python ml_workshop/17_demo_integration.py --rollback

Only the local demo is added. The existing route_eta_model.joblib and metrics,
routing, tracking, accounts, assignment, original dataset and notebook are not
modified. Run in the same Python environment that froze the models.
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import os
import shutil
from datetime import datetime, timezone
import joblib
import pandas as pd
import sklearn

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "ml_workshop" / "output"
DEST = ROOT / "eta_model" / "models" / "eta_demo_v17"
STATE = OUT / "17_demo_integration"
INSTALL_RECORD = STATE / "17_install_manifest.json"
API_PATH = ROOT / "backend" / "app" / "api" / "v1" / "eta_demo.py"
MAIN_PATH = ROOT / "backend" / "app" / "main.py"
FRONT_PATH = ROOT / "frontend" / "src" / "pages" / "ModelEvaluationPage.jsx"
TASKS = {"map_estimate": "estimate_only", "map_api_forecast": "forecast_only", "map_api_live": "api_only"}
FEATURES = ["route_id", "osrm_distance_km", "osrm_time_min", "hour", "day_of_week", "is_peak", "is_weekend"]
# Backend registration occurs before the application's frontend static mount.
MAIN_ANCHOR = 'app.include_router(trips_router, prefix="/api/v1")'
FRONT_ANCHOR = '<ErrorAlert title="Chưa có dữ liệu đánh giá">{error}</ErrorAlert>'
FRONT_CARD = r'''{/* STEP17_ETA_DEMO_BEGIN */}
      <div className="rounded-xl border p-4 space-y-2">
        <h2 className="font-semibold">Demo mô hình ETA cải tiến · 13 tuyến cố định</h2>
        <p className="text-sm text-muted-foreground">
          Random Forest chuyên biệt theo tác vụ. Kết quả validation, chưa có test độc lập sau đóng băng.
          Các chỉ số bên dưới thuộc model web cũ; không phải kết quả của model demo mới.
        </p>
        <a className="inline-flex rounded-md bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground"
           href={(import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "") + "/eta-demo"}
           target="_blank" rel="noopener noreferrer">Mở demo ETA cải tiến</a>
      </div>
      {/* STEP17_ETA_DEMO_END */}

      '''


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    return sha_bytes(Path(path).read_bytes())


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def rel(path):
    return path.relative_to(ROOT).as_posix()


def jread(path):
    return json.loads(path.read_text(encoding="utf-8"))


def jbytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".step17-tmp")
    require(not tmp.exists(), "Temporary path already exists: " + str(tmp))
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def preflight():
    s14, s15 = OUT / "14_model_selection", OUT / "15_submission_evaluation"
    m14 = jread(s14 / "14_frozen_manifest.json")
    m15 = jread(s15 / "15_evaluation_manifest.json")
    require(m14["stage"] == "FROZEN_PENDING_NEW_HOLDOUT" and not m14["future_holdout_evaluated"],
            "Unexpected step 14 stage")
    require(m15["stage"] == "SUBMISSION_EVIDENCE_COMPLETE_NEW_HOLDOUT_PENDING"
            and m14["frozen_at_utc"] == m15["frozen_at_utc"],
            "Step 14 and step 15 are not from the same frozen run")
    require(m14["features"] == FEATURES and m14["target"] == "target_factor", "Unexpected model input schema")
    require(m14["sklearn"] == sklearn.__version__,
            "scikit-learn mismatch: frozen=" + m14["sklearn"] + ", current=" + sklearn.__version__
            + ". Use the exact environment from Step 14. Do NOT force-load incompatible models.")
    input_hashes = {str(k).replace("\\","/"):v for k,v in m15["input_sha256"].items()}
    require(sha(s14 / "14_frozen_manifest.json") == input_hashes["14_model_selection/14_frozen_manifest.json"],
            "Frozen manifest changed since step 15")
    for file, digest in m14["model_sha256"].items():
        require(sha(s14 / file) == digest, "Model checksum mismatch: " + file)
    for file, digest in m14["frozen_auxiliary_sha256"].items():
        require(sha(s14 / file) == digest, "Step 14 checksum mismatch: " + file)
    comparison_path = s15 / "15_same_validation_comparison.csv"
    require(sha(comparison_path) == m15["output_sha256"][comparison_path.name], "Step 15 comparison changed")
    registry_path = s14 / "14_frozen_route_reference.csv"
    refs = pd.read_csv(registry_path)
    ev = pd.read_csv(comparison_path)
    require(refs.route_id.is_unique and set(refs.route_id) == {f"R{i}" for i in range(1,14)},
            "Expected exactly R1-R13")
    require(int(m14["historical_rows"]) == int(m15["historical_rows"]), "Row count mismatch")
    require(set(m14["tasks"]) == set(TASKS), "Task mismatch")
    require(set(map(tuple, ev[["protocol","label_type"]].to_numpy())) ==
            {("period",t) for t in TASKS} | {("global","map_api_forecast"),("global","map_api_live")}
            and len(ev)==5 and ev.evidence_status.eq("DEVELOPMENT_VALIDATION_NOT_FINAL_TEST").all(),
            "Unexpected development validation comparison")
    scores = ev[["pooled_mae_min","selected_mae_min","baseline_mae_min","reduction_pct"]]
    require(scores.notna().all().all() and all(math.isfinite(float(v)) for v in scores.to_numpy().ravel()),
            "Invalid validation metrics")
    task_registry, artifacts, smoke = {}, {}, []
    for task, name in TASKS.items():
        t = m14["tasks"][task]
        allowed = {f"R{i}" for i in range(1,14 if task=="map_estimate" else 4)}
        require(t["model"] == name and set(t["supported_routes"]) == allowed
                and t["artifact"].replace("\\","/") == f"frozen_models/{name}.joblib",
                "Unexpected task registry: " + task)
        require(ev.loc[ev.label_type.eq(task),"selected_model"].eq(name).all(), "Selection mismatch")
        # Models are local trusted artifacts generated by your Step 14, not untrusted uploads.
        file = s14 / t["artifact"]
        model = joblib.load(file)
        require(list(model.feature_names_in_) == FEATURES, "Pipeline feature mismatch: " + name)
        rr = refs[refs.route_id.isin(allowed)].copy()
        cat = model.named_steps["preprocess"].named_transformers_["route"].categories_[0]
        require(set(cat) == allowed, "Encoder trained on unexpected routes: "+name)
        for hour, weekday in [(7,0),(12,6),(17,2),(21,4)]:
            X = rr[["route_id","osrm_distance_km","osrm_time_min"]].assign(
                hour=hour, day_of_week=weekday, is_peak=int(hour in {7,8,9,15,16,17,18,19}),
                is_weekend=int(weekday>=5))[FEATURES]
            require((X[["osrm_distance_km","osrm_time_min"]]>0).all().all(), "Invalid OSRM reference")
            factors = model.predict(X)
            for row, ratio in zip(X.itertuples(index=False),factors):
                eta = float(row.osrm_time_min * ratio)
                require(math.isfinite(eta) and eta>0, "Non-positive or invalid prediction")
                smoke.append(dict(label_type=task,model=name,route_id=row.route_id,hour=hour,
                                  day_of_week=weekday,osrm_time_min=row.osrm_time_min,
                                  predicted_eta_min=eta, status="PASS_INFERENCE_ONLY"))
        task_registry[task]={"model":name,"supported_routes":list(t["supported_routes"])}
        artifacts[name+".joblib"]=file.read_bytes()
    artifacts[registry_path.name]=registry_path.read_bytes()
    artifacts[comparison_path.name]=comparison_path.read_bytes()
    artifacts["demo_manifest.json"]=jbytes(dict(stage="EXPERIMENTAL_DEMO_ONLY",
        sklearn=sklearn.__version__,historical_rows=m14["historical_rows"],frozen_at_utc=m14["frozen_at_utc"],
        features=FEATURES,tasks=task_registry,artifact_sha256={k:sha_bytes(v) for k,v in artifacts.items()},
        independent_test="NOT_EVALUATED",measured_vehicle_test="NOT_AVAILABLE"))
    print("===== 17. ETA DEMO INTEGRATION =====")
    print(f"Frozen manifest and all 4 model hashes: PASS | sklearn {sklearn.__version__}")
    for task,t in task_registry.items():
        print(f"{task}: {t['model']} | {len(t['supported_routes'])} supported routes")
    print(f"Inference smoke checks: {len(smoke)} PASS | 0 FAIL (not MAE / not validation)")
    print("Independent test: NOT_EVALUATED. Models predict map proxies only.")
    return artifacts,pd.DataFrame(smoke)


def patched_files():
    originals = {MAIN_PATH: MAIN_PATH.read_bytes(), FRONT_PATH: FRONT_PATH.read_bytes()}
    main = originals[MAIN_PATH].decode("utf-8-sig")
    front = originals[FRONT_PATH].decode("utf-8-sig")
    require(main.count(MAIN_ANCHOR)==1 and "eta_demo_router" not in main,
            "Backend app/main.py differs or already modified; no files changed. Send the current file for review.")
    require(front.count(FRONT_ANCHOR)==1 and "STEP17_ETA_DEMO_BEGIN" not in front,
            "ModelEvaluationPage.jsx differs or already modified; no files changed. Send the current file for review.")
    require(not API_PATH.exists() and not DEST.exists(), "Demo files already exist; use --rollback if installed")
    main = main.replace(MAIN_ANCHOR, MAIN_ANCHOR +
                        '\n\n# STEP17 ETA demo: separate router; legacy APIs unchanged\n'
                        'from app.api.v1.eta_demo import router as eta_demo_router\n'
                        'app.include_router(eta_demo_router, prefix="/api/v1")')
    front = front.replace(FRONT_ANCHOR, FRONT_CARD + FRONT_ANCHOR)
    compile(main,str(MAIN_PATH),"exec")
    compile(API_SOURCE,str(API_PATH),"exec")
    return originals,{MAIN_PATH:main.encode("utf-8"),FRONT_PATH:front.encode("utf-8")}


def installed_record():
    record=jread(INSTALL_RECORD)
    for p,digest in record["installed_sha256"].items():
        require(sha(ROOT/p)==digest, "Installed file modified: "+p+". Stop; preserve manual changes.")
    for p,digest in record["backup_sha256"].items():
        require(sha(ROOT/p)==digest, "Backup modified: "+p)
    return record


def install(artifacts,smoke):
    if INSTALL_RECORD.is_file():
        installed_record()
        print("Already installed; existing files verified. No changes. Use --rollback to remove.")
        return
    originals,patched=patched_files()
    additions={API_PATH:API_SOURCE.encode("utf-8"),**{DEST/name:data for name,data in artifacts.items()}}
    backups={STATE/"backup"/("app_main.py" if p==MAIN_PATH else "ModelEvaluationPage.jsx"):v for p,v in originals.items()}
    require(not any(p.exists() for p in backups), "Existing backups detected. Stop to avoid overwriting.")
    require(not any(p.exists() for p in additions), "Existing step 17 files detected.")
    changes={**patched,**additions}
    record=dict(stage="DEMO_INSTALLED_NOT_PRODUCTION",installed_at_utc=datetime.now(timezone.utc).isoformat(),
                backup_to_original={rel(b):rel(p) for b,p in zip(backups,originals)},
                backup_sha256={rel(p):sha_bytes(v) for p,v in backups.items()},
                installed_sha256={rel(p):sha_bytes(v) for p,v in changes.items()},
                added_files=[rel(p) for p in additions],legacy_model_overwritten=False)
    done=[]
    try:
        for path,data in backups.items():
            write_bytes(path,data)
        for path,data in changes.items():
            write_bytes(path,data)
            done.append(path)
        smoke.to_csv(STATE/"17_inference_smoke.csv",index=False,encoding="utf-8-sig")
        write_bytes(INSTALL_RECORD,jbytes(record))
    except Exception:
        for path in reversed(done):
            if path in originals:
                write_bytes(path,originals[path])
            else:
                path.unlink(missing_ok=True)
        for path in backups:
            path.unlink(missing_ok=True)
        if DEST.is_dir() and not any(DEST.iterdir()):
            DEST.rmdir()
        raise
    print("INSTALL: PASS")
    print("Backend: registered /api/v1/eta-demo, /registry and /predict")
    print("Frontend: added demo link to ModelEvaluationPage.jsx")
    print("Old model + metrics, tracking, routing, raw data and notebook: UNCHANGED")
    print("Backup + smoke results:",STATE)
    print("Restart backend. Demo URL: http://127.0.0.1:8000/api/v1/eta-demo")
    print("Rebuild frontend to see demo link on the existing model evaluation page.")


def rollback():
    require(INSTALL_RECORD.is_file(),"No step 17 install manifest")
    record=installed_record()
    # Rollback only files owned by this installation. Stop if user changed them.
    for backup, original in record["backup_to_original"].items():
        write_bytes(ROOT/original,(ROOT/backup).read_bytes())
    for file in record["added_files"]:
        (ROOT/file).unlink()
    if DEST.is_dir() and not any(DEST.iterdir()):
        DEST.rmdir()
    # Keep historical evidence and backups, but archive backup filenames to allow reinstall.
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    archive=STATE/"rollback_history"/stamp
    archive.mkdir(parents=True)
    for backup in record["backup_to_original"]:
        shutil.move(ROOT/backup,archive/Path(backup).name)
    shutil.move(INSTALL_RECORD,archive/INSTALL_RECORD.name)
    print("ROLLBACK: PASS. Restart backend and rebuild frontend.")
    print("Old model and metrics were never overwritten.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    for flag in ("--check","--install","--rollback"):
        group.add_argument(flag,action="store_true")
    args=parser.parse_args()
    if args.rollback:
        rollback()
        return
    artifacts,smoke=preflight()
    if args.check:
        if INSTALL_RECORD.is_file():
            installed_record()
            print("Existing installation integrity: PASS")
        else:
            patched_files()
            print("Existing website source anchors: PASS")
        print("CHECK ONLY: no website files changed.")
    else:
        install(artifacts,smoke)


# The backend module (including the standalone, same-origin demo web page) is
# bundled below, so only this installer needs to be downloaded.

API_SOURCE = '"""Demo-only fixed-route ETA API and page. Never called by legacy dispatch APIs."""\nfrom functools import lru_cache\nfrom pathlib import Path\nfrom datetime import datetime, timezone, timedelta\nimport hashlib\nimport json\nimport math\nimport logging\n\nimport joblib\nimport pandas as pd\nimport sklearn\nfrom fastapi import APIRouter, HTTPException\nfrom fastapi.responses import HTMLResponse\nfrom pydantic import BaseModel\n\nrouter = APIRouter(tags=["ETA demo (frozen candidates)"])\nROOT = Path(__file__).resolve().parents[4]\nART = ROOT / "eta_model" / "models" / "eta_demo_v17"\nVN = timezone(timedelta(hours=7))\nTASKS = {"map_estimate": "estimate_only", "map_api_forecast": "forecast_only", "map_api_live": "api_only"}\nFEATURES = ["route_id", "osrm_distance_km", "osrm_time_min", "hour", "day_of_week", "is_peak", "is_weekend"]\nNOTICE = "Nhãn proxy bản đồ, chưa kiểm thử độc lập sau đóng băng; không phải ETA đo xe thật."\nLOG = logging.getLogger(__name__)\n\n\ndef sha(path):\n    return hashlib.sha256(path.read_bytes()).hexdigest()\n\n\n@lru_cache(maxsize=1)\ndef load_demo():\n    """Trust only the exact locally frozen files checked at installation."""\n    manifest = json.loads((ART / "demo_manifest.json").read_text(encoding="utf-8"))\n    if manifest["sklearn"] != sklearn.__version__ or manifest["features"] != FEATURES:\n        raise ValueError("Version or feature mismatch")\n    for file, digest in manifest["artifact_sha256"].items():\n        if sha(ART / file) != digest:\n            raise ValueError("Artifact changed: " + file)\n    ref = pd.read_csv(ART / "14_frozen_route_reference.csv", keep_default_na=False)\n    ev = pd.read_csv(ART / "15_same_validation_comparison.csv")\n    if not ref.route_id.is_unique:\n        raise ValueError("Duplicate routes")\n    models = {}\n    for task, name in TASKS.items():\n        model = joblib.load(ART / (name + ".joblib"))\n        if list(model.feature_names_in_) != FEATURES:\n            raise ValueError("Incorrect model schema")\n        models[task] = model\n    return manifest, ref.set_index("route_id"), ev, models\n\n\ndef ready():\n    try:\n        return load_demo()\n    except Exception as exc:\n        LOG.exception("Step 17 artifacts not ready")\n        raise HTTPException(status_code=503, detail="Model demo chưa sẵn sàng. Kiểm tra log backend và bước 17.") from exc\n\n\n@router.get("/eta-demo/registry")\ndef demo_registry():\n    m, refs, ev, _ = ready()\n    return {\n        "mode": "EXPERIMENTAL_DEMO_ONLY",\n        "historical_rows": m["historical_rows"],\n        "frozen_at_utc": m["frozen_at_utc"],\n        "independent_test": "NOT_EVALUATED",\n        "measured_vehicle_test": "NOT_AVAILABLE",\n        "notice": NOTICE,\n        "tasks": m["tasks"],\n        "routes": [\n            dict(route_id=rid, route_name=str(r.route_name), osrm_distance_km=float(r.osrm_distance_km),\n                 osrm_time_min=float(r.osrm_time_min), route_match=str(r.osrm_route_match_status),\n                 geometry_verified=str(r.geometry_verified))\n            for rid, r in refs.iterrows()\n        ],\n        "validation": ev[["protocol", "label_type", "samples", "selected_model", "pooled_mae_min",\n                          "selected_mae_min", "baseline_mae_min", "reduction_pct"]].to_dict(orient="records"),\n    }\n\n\nclass DemoRequest(BaseModel):\n    route_id: str\n    label_type: str\n    departure_time: datetime\n\n\n@router.post("/eta-demo/predict")\ndef demo_predict(payload: DemoRequest):\n    m, refs, _, models = ready()\n    task = payload.label_type\n    rid = payload.route_id.strip().upper()\n    if task not in TASKS:\n        raise HTTPException(status_code=422, detail="Chọn một tác vụ dự báo có hỗ trợ.")\n    if rid not in m["tasks"][task]["supported_routes"] or rid not in refs.index:\n        raise HTTPException(status_code=422, detail="Mô hình này chưa hỗ trợ tuyến đã chọn. Không tự chuyển sang model khác.")\n    dt = payload.departure_time\n    dt = dt.replace(tzinfo=VN) if dt.tzinfo is None else dt.astimezone(VN)\n    r = refs.loc[rid]\n    hour, weekday = dt.hour, dt.weekday()\n    duration, distance = float(r.osrm_time_min), float(r.osrm_distance_km)\n    if not all(math.isfinite(v) and v > 0 for v in [duration, distance]):\n        raise HTTPException(status_code=503, detail="Tham chiếu OSRM không hợp lệ.")\n    X = pd.DataFrame([dict(route_id=rid, osrm_distance_km=distance, osrm_time_min=duration,\n                           hour=hour, day_of_week=weekday, is_peak=int(hour in {7,8,9,15,16,17,18,19}),\n                           is_weekend=int(weekday >= 5))], columns=FEATURES)\n    try:\n        factor = float(models[task].predict(X)[0])\n        eta = duration * factor\n        if not math.isfinite(eta) or eta <= 0:\n            raise ValueError("Invalid ETA")\n    except Exception as exc:\n        LOG.exception("Demo prediction failed")\n        raise HTTPException(status_code=503, detail="Không dự báo được. Không tự tạo kết quả.") from exc\n    return dict(route_id=rid, route_name=str(r.route_name), label_type=task,\n                model=TASKS[task], departure_time_local=dt.isoformat(), hour=hour,\n                day_of_week=weekday, is_peak=int(hour in {7,8,9,15,16,17,18,19}), \n                osrm_distance_km=distance, osrm_time_min=duration, predicted_factor=round(factor, 5),\n                predicted_eta_min=round(eta, 3), route_match=str(r.osrm_route_match_status),\n                geometry_verified=str(r.geometry_verified), prediction_source="frozen_rf_proxy_demo",\n                independent_test="NOT_EVALUATED", notice=NOTICE)\n\n\n@router.get("/eta-demo", response_class=HTMLResponse, include_in_schema=False)\ndef eta_demo_page():\n    return PAGE\n\n\nPAGE = r"""<!doctype html>\n<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n<title>ETA 13 tuyến – Demo mô hình cải tiến</title>\n<style>\n*{box-sizing:border-box}body{margin:0;background:#f5f7fb;color:#182339;font:15px/1.6 system-ui,Segoe UI,sans-serif}\nheader{background:#152944;color:white;padding:28px 6vw}header a{color:#b9d9f9;text-decoration:none}header h1{margin:6px 0 0;font-size:28px}\nmain{max-width:1150px;margin:auto;padding:24px 20px 50px}.intro{background:#fff4da;border:1px solid #eacb83;padding:12px 16px;border-radius:9px;color:#674b16;margin:0 0 20px}\n.layout{display:grid;grid-template-columns:1fr 1fr;gap:18px}.card{background:white;border:1px solid #dce3ed;border-radius:12px;padding:20px;margin-bottom:18px;min-width:0}\nh2{font-size:19px;margin:0 0 12px}label{display:block;font-weight:600;margin-top:10px}select,input,button{width:100%;font:inherit;padding:10px;border-radius:7px;border:1px solid #b8c6d6;background:white;color:#182339;margin:4px 0}\nbutton{background:#177465;border:0;color:white;font-weight:650;cursor:pointer;margin-top:16px}button:disabled{opacity:.55;cursor:wait}\n.muted{font-size:13px;color:#54657b}.num{font-size:36px;font-weight:700;color:#177465;line-height:1.4}\n.metrics{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:12px 0}.metric{background:#f1f5f8;border-radius:8px;padding:10px}.metric b{display:block;font-size:20px}.scroll{overflow-x:auto}\ntable{border-collapse:collapse;width:100%;font-size:13px;white-space:nowrap}th,td{border-bottom:1px solid #e1e7ef;padding:9px;text-align:left}th{background:#f0f4f8}td:last-child{font-weight:650;color:#177465}\n#error{color:#b42318;white-space:pre-wrap}#status{font-size:13px;color:#53657d}.formula{font-weight:600;color:#334155}\n@media(max-width:760px){.layout{grid-template-columns:1fr}main{padding:16px}.card{padding:15px}header h1{font-size:24px}}\n</style></head><body>\n<header><a href="/">← Website Logistics ETA</a><h1>Dự báo ETA – mô hình cải tiến</h1><div>13 tuyến cố định · Random Forest · dữ liệu lịch sử</div></header>\n<main>\n<div class="intro"><b>Chế độ demo nghiên cứu.</b> Dự đoán nhãn thời gian từ bản đồ, không phải thời gian đo bằng xe thật. Model đã đóng băng nhưng chưa có test độc lập mới. Không truy vấn TomTom/OSRM trực tiếp và không thay model vận hành.</div>\n<p id="status" role="status">Đang nạp model...</p>\n<div class="layout">\n<section class="card"><h2>1. Chọn tác vụ và tuyến</h2>\n<form id="form">\n<label for="task">Loại nhãn cần dự đoán</label><select id="task" required><option value="map_estimate">Map Estimate (13 tuyến)</option><option value="map_api_forecast">TomTom Forecast (R1–R3)</option><option value="map_api_live">TomTom Live proxy (R1–R3)</option></select>\n<label for="route">Tuyến cố định</label><select id="route" required></select>\n<label for="departure">Giờ khởi hành (UTC+7)</label><input type="datetime-local" id="departure" required>\n<div class="muted" id="scope"></div><button type="submit" id="run" disabled>Dự báo ETA</button></form>\n<p id="error" role="alert"></p></section>\n<section class="card"><h2>2. Kết quả dự báo</h2><p class="muted" id="empty">Chọn tuyến và bấm Dự báo ETA.</p>\n<div id="output" hidden><div class="num"><span id="eta"></span> phút</div><div class="muted">ETA dự đoán theo nhãn bản đồ</div>\n<div id="chosen" style="font-weight:600;margin-top:8px"></div>\n<div class="metrics"><div class="metric">OSRM lưu trữ<b id="osrm"></b></div><div class="metric">Hệ số dự đoán<b id="factor"></b></div><div class="metric">Khoảng cách OSRM<b id="distance"></b></div><div class="metric">Khung giờ<b id="peak"></b></div></div>\n<p class="formula">ETA = thời gian tham chiếu OSRM × hệ số RF</p><p class="muted" id="detail"></p>\n<p class="muted" id="geometry"></p></div></section>\n</div>\n<section class="card"><h2>3. Minh chứng cải tiến trên validation</h2><p class="muted">Các hàng sau là kết quả lưu từ bước 13/14/15 trên cùng validation IDs trong từng tác vụ. Period và Global có tập mẫu khác nhau; không cộng gộp. Số liệu không phải MAE kiểm thử mới của model vừa dự báo.</p>\n<div class="scroll"><table><thead><tr><th>Giao thức</th><th>Nhãn</th><th>Số mẫu</th><th>RF gộp (phút)</th><th>RF chọn (phút)</th><th>Baseline tốt nhất (phút)</th><th>Giảm MAE</th></tr></thead><tbody id="validation"></tbody></table></div></section>\n</main>\n<script>\nconst $=id=>document.getElementById(id); let registry=null;\nconst base=location.pathname.replace(/\\/$/,"");\nconst names={map_estimate:"Map Estimate",map_api_forecast:"TomTom Forecast",map_api_live:"TomTom Live"};\nconst fmt=(v,d=3)=>Number(v).toLocaleString("vi-VN",{maximumFractionDigits:d});\nasync function api(path, options){const res=await fetch(base+path, options);const data=await res.json();if(!res.ok)throw Error(typeof data.detail==="string"?data.detail:"Yêu cầu không hợp lệ");return data}\nfunction clearOutput(){$("output").hidden=true;$("empty").hidden=false;$("error").textContent=""}\nfunction changeTask(){\n  if(!registry)return;\n  const t=registry.tasks[$("task").value],previous=$("route").value;\n  $("route").replaceChildren();\n  for(const r of registry.routes.filter(r=>t.supported_routes.includes(r.route_id))){\n    const o=new Option(r.route_id+" – "+r.route_name,r.route_id);$("route").add(o)\n  }\n  if(t.supported_routes.includes(previous)) $("route").value=previous;\n  $("scope").textContent="Model: "+t.model+" · "+t.supported_routes.length+" tuyến. Chọn tác vụ trước khi dự báo.";\n  clearOutput()\n}\n$("departure").value=new Date(Date.now()+7*3600000).toISOString().slice(0,16);\n$("task").addEventListener("change",changeTask);\n$("route").addEventListener("change",clearOutput);\n$("departure").addEventListener("change",clearOutput);\n$("form").addEventListener("submit",async e=>{\n  e.preventDefault();clearOutput();const controls=[$("task"),$("route"),$("departure"),$("run")];controls.forEach(c=>c.disabled=true);\n  try{\n    const result=await api("/predict",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({route_id:$("route").value,label_type:$("task").value,departure_time:$("departure").value+":00+07:00"})});\n    $("eta").textContent=fmt(result.predicted_eta_min);$("chosen").textContent=result.route_id+" – "+result.route_name;\n    $("osrm").textContent=fmt(result.osrm_time_min,2)+" phút";$("factor").textContent=fmt(result.predicted_factor,5);\n    $("distance").textContent=fmt(result.osrm_distance_km,2)+" km";$("peak").textContent=result.is_peak?"Cao điểm":"Ngoài cao điểm";\n    $("detail").textContent="Model "+result.model+" · "+result.departure_time_local+" · "+names[result.label_type];\n    $("geometry").textContent="Tham chiếu tuyến: "+result.route_match+". Chưa có bằng chứng xác minh đầy đủ hình học tuyến. Đây là suy luận trên tham chiếu đã lưu.";\n    $("empty").hidden=true;$("output").hidden=false;\n  }catch(e){$("error").textContent=e.message}finally{controls.forEach(c=>c.disabled=false)}\n});\n(async()=>{try{\n  registry=await api("/registry");changeTask();$("run").disabled=false;\n  $("status").textContent=fmt(registry.historical_rows,0)+" nhãn lịch sử · "+registry.routes.length+" tuyến · Đóng băng "+registry.frozen_at_utc+" · Test mới: chưa đánh giá";\n  for(const r of registry.validation){\n    const tr=document.createElement("tr");\n    for(const v of [r.protocol,names[r.label_type],r.samples,fmt(r.pooled_mae_min,4),fmt(r.selected_mae_min,4),fmt(r.baseline_mae_min,4),fmt(r.reduction_pct,2)+"%"]){\n      const td=document.createElement("td");td.textContent=String(v);tr.appendChild(td)\n    }$("validation").appendChild(tr)\n  }\n}catch(e){$("status").textContent="Không nạp được model demo";$("error").textContent=e.message}})();\n</script>\n</body></html>"""\n'

if __name__ == "__main__":
    main()
