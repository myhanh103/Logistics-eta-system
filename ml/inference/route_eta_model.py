"""
Dự báo ETA cho các tuyến ứng viên (dùng trong POST /api/v1/routes/compare).

    from ml.inference.route_eta_model import predict_route_etas
    etas = predict_route_etas(routes, departure_time)
    # routes: [{"distance_km": 5.3, "osrm_duration_min": 9.8, ...}, ...]
    # etas:   [14.2, 15.0, ...]  (phút)  hoặc None nếu model không dùng được

Hàm không bao giờ raise: lỗi nào cũng trả về None để backend quay về thời gian OSRM.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

import joblib

from ml.inference.eta_features import build_feature_frame

logger = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "route_eta_model.joblib"

# Giới hạn an toàn cho hệ số kẹt xe dự báo (ETA / thời gian OSRM), dùng khi model
# không lưu ratio_range. Thời gian OSRM ở TP.HCM có thể thấp hơn thực tế 3-5 lần
# vào giờ cao điểm, nên không đặt trần quá thấp.
MIN_RATIO, MAX_RATIO = 0.5, 8.0

VN_TZ = timezone(timedelta(hours=7))

_cache: dict = {}
_lock = Lock()


def load_model(path: Path = MODEL_PATH):
    """Nạp model một lần, nạp lại nếu file .joblib thay đổi (sau khi train lại)."""
    path = Path(path)
    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        logger.warning("Không tìm thấy model ETA: %s", path)
        return None
    with _lock:
        cached = _cache.get(path)
        if cached and cached[0] == mtime:
            return cached[1]
        try:
            bundle = joblib.load(path)
        except Exception:  # file hỏng, khác phiên bản sklearn...
            logger.exception("Không nạp được model ETA: %s", path)
            return None
        _cache[path] = (mtime, bundle)
        return bundle


def model_info(path: Path = MODEL_PATH) -> dict | None:
    bundle = load_model(path)
    if bundle is None:
        return None
    return {key: bundle.get(key) for key in ("version", "trained_at", "reference", "metrics")}


def predict_route_etas(routes: list[dict], departure_time: datetime, path: Path = MODEL_PATH):
    """Trả về danh sách ETA (phút) theo đúng thứ tự `routes`, hoặc None nếu không dự báo được."""
    if not routes:
        return None
    bundle = load_model(path)
    if bundle is None:
        return None
    # Giờ khởi hành có múi giờ (vd. ...Z) -> đổi về giờ Việt Nam, vì model học theo giờ địa phương
    if departure_time.tzinfo is not None:
        departure_time = departure_time.astimezone(VN_TZ).replace(tzinfo=None)
    try:
        reference = [float(route["osrm_duration_min"]) for route in routes]
        distances = [float(route["distance_km"]) for route in routes]
        if any(not math.isfinite(v) or v <= 0 for v in reference + distances):
            return None
        features = build_feature_frame([departure_time] * len(routes), distances, reference)
        ratios = bundle["model"].predict(features[bundle["features"]])
    except Exception:
        logger.exception("Dự báo ETA bằng model thất bại")
        return None

    low, high = bundle.get("ratio_range") or (MIN_RATIO, MAX_RATIO)
    etas = []
    for ref, ratio in zip(reference, ratios):
        ratio = min(max(float(ratio), low), high)
        etas.append(round(ref * ratio, 1))
    return etas
