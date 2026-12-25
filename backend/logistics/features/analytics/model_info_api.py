import json
import logging

from fastapi import APIRouter, HTTPException

from eta_model.inference.route_eta_model import MODEL_PATH, load_model

logger = logging.getLogger(__name__)
router = APIRouter()

from logistics.core.paths import REPOSITORY_DIR as REPO_ROOT
METRICS_PATH = MODEL_PATH.with_suffix(".metrics.json")
BENCHMARK_DIR = REPO_ROOT / "docs" / "benchmark"


def _latest_benchmark():
    files = sorted(BENCHMARK_DIR.glob("benchmark_*.json"))
    if not files:
        return None
    try:
        return json.loads(files[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("Không đọc được benchmark %s", files[-1], exc_info=True)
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
