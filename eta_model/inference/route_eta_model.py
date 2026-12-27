from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

import joblib

from eta_model.inference.eta_features import PEAK_HOURS, build_feature_frame

logger = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "route_eta_model.joblib"
METRICS_PATH = Path(__file__).resolve().parents[1] / "models" / "route_eta_model.metrics.json"

MIN_RATIO, MAX_RATIO = 0.5, 8.0

VN_TZ = timezone(timedelta(hours=7))

_cache: dict = {}
_lock = Lock()


def load_model(path: Path = MODEL_PATH):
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
        except Exception:
            logger.exception("Không nạp được model ETA: %s", path)
            return None
        bundle["model"].n_jobs = 1
        _cache[path] = (mtime, bundle)
        return bundle


def model_info(path: Path = MODEL_PATH) -> dict | None:
    bundle = load_model(path)
    if bundle is None:
        return None
    return {key: bundle.get(key) for key in ("version", "trained_at", "reference", "metrics")}


def predict_with_checks(routes: list[dict], departure_time: datetime, path: Path = MODEL_PATH):
    if departure_time.tzinfo is not None:
        departure_time = departure_time.astimezone(VN_TZ).replace(tzinfo=None)
    checks = {"ratio_clamped": False, "out_of_domain": False, "is_peak": departure_time.hour in PEAK_HOURS}
    bundle = load_model(path) if routes else None
    if bundle is None:
        return None, checks
    try:
        reference = [float(route["osrm_duration_min"]) for route in routes]
        distances = [float(route["distance_km"]) for route in routes]
        if any(not math.isfinite(v) or v <= 0 for v in reference + distances):
            return None, {**checks, "out_of_domain": True}
        features = build_feature_frame([departure_time] * len(routes), distances, reference)
        ratios = [float(ratio) for ratio in bundle["model"].predict(features[bundle["features"]])]
    except Exception:
        logger.exception("Dự báo ETA bằng model thất bại")
        return None, {**checks, "ratio_clamped": None, "out_of_domain": None}

    low, high = bundle.get("ratio_range") or (MIN_RATIO, MAX_RATIO)
    checks["ratio_clamped"] = any(ratio <= low + 1e-9 or ratio >= high - 1e-9 for ratio in ratios)
    checks["out_of_domain"] = any(
        km < 1.0 or km > 15.0 or (km / ref * 60.0) < 8.0 or (km / ref * 60.0) > 65.0
        for km, ref in zip(distances, reference)
    )
    return [round(ref * min(max(ratio, low), high), 1) for ref, ratio in zip(reference, ratios)], checks


def predict_route_etas(routes: list[dict], departure_time: datetime, path: Path = MODEL_PATH):
    return predict_with_checks(routes, departure_time, path)[0]


def get_route_uncertainty_min(route_id: str | None, metrics_path: Path = METRICS_PATH) -> float | None:
    if not route_id:
        return None
    rid = str(route_id).upper()
    if rid not in {"R1", "R3"}:
        return None
    try:
        data = json.loads(Path(metrics_path).read_text(encoding="utf-8"))
        loor = data.get("metrics", {}).get("leave_one_route_out", {})
        mae = loor.get(rid, {}).get("rf_new_ratio", {}).get("mae_min")
        return float(mae) if mae is not None else None
    except Exception:
        return None


def get_model_uncertainty_min(metrics_path: Path = METRICS_PATH) -> float | None:
    try:
        data = json.loads(Path(metrics_path).read_text(encoding="utf-8"))
        overall = data.get("metrics", {}).get("time_split", {}).get("overall", {})
        mae = overall.get("rf_new_ratio", {}).get("mae_min")
        return float(mae) if mae is not None else None
    except Exception:
        return None


def inspect_eta_prediction(
    routes: list[dict],
    departure_time: datetime,
    path: Path = MODEL_PATH,
) -> dict:
    """Return diagnostic metadata for ETA predictions."""
    _, checks = predict_with_checks(routes, departure_time, path)
    return checks
