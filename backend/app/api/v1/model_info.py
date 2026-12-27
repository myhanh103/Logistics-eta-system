"""
GET /api/v1/model/metrics: kết quả đánh giá model ETA cho trang "Đánh giá mô hình".

Đọc eta_model/models/route_eta_model.metrics.json (do eta_model/training/train_route_eta_model.py
tạo ra) và kết quả đo thời gian phản hồi mới nhất trong docs/benchmark/ nếu có.
"""

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

from eta_model.inference.route_eta_model import MODEL_PATH, load_model

router = APIRouter()

REPO_ROOT = Path(__file__).resolve().parents[4]
METRICS_PATH = MODEL_PATH.with_suffix(".metrics.json")
BENCHMARK_DIR = REPO_ROOT / "docs" / "benchmark"


def _latest_benchmark():
    files = sorted(BENCHMARK_DIR.glob("benchmark_*.json"))
    if not files:
        return None
    try:
        return json.loads(files[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@router.get("/model/metrics", tags=["Model"], summary="Kết quả đánh giá model ETA (Baseline / RF cũ / RF mới)")
def get_model_metrics():
    if not METRICS_PATH.exists():
        raise HTTPException(
            status_code=404,
            detail="Chưa có báo cáo đánh giá. Chạy: python eta_model/training/train_route_eta_model.py",
        )
    try:
        report = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    except ValueError:
        raise HTTPException(status_code=500, detail="File báo cáo đánh giá bị lỗi định dạng.")

    report["model_loaded"] = load_model() is not None
    report["latest_benchmark"] = _latest_benchmark()
    return report


# STEP19: verified research evidence separate from legacy model/metrics
@router.get("/model/research-metrics", tags=["Model"], summary="Danh gia nghien cuu ETA 13 tuyen")
def get_research_metrics():
    path = REPO_ROOT / "data" / "eta_research_report_v19.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(status_code=503, detail="Chua co bao cao nghien cuu. Chay buoc 19.")
