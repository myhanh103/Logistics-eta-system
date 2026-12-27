"""Cảnh báo trễ có xét độ bất định: hồi quy phân vị dự báo thời gian đến ở mức tin cậy cao.

Quy tắc cũ (hệ thống ETA): at_risk khi (giờ đến dự kiến) cách deadline < 5 phút, bất kể ETA ngắn hay dài.
Ở đây: at_risk khi giờ đến ở phân vị q (mặc định 0.85) vượt deadline. ETA dài/ít chắc chắn thì cảnh báo sớm hơn,
ETA ngắn/chắc chắn thì không báo nhầm. Mức `late` (ETA điểm đã vượt deadline) giữ nguyên như hệ thống cũ.

Chỉ bật khi đặt EXT_RISK_MODEL=1 VÀ có file model (huấn luyện bằng scripts/train_risk_model.py); thiếu một trong hai
thì dùng quy tắc cũ. Model huấn luyện trên GPS mô phỏng, cần huấn luyện lại bằng dữ liệu đo thật trước khi tin dùng.
"""

import logging
import os
import threading
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

FEATURES = ["eta", "dist", "speed", "hour", "n_rem", "warn_slow"]
DEFAULT_PATH = Path(__file__).resolve().parents[1] / "data" / "risk_model.joblib"
_lock = threading.Lock()
_cache: Dict[str, Any] = {}


def enabled() -> bool:
    return os.environ.get("EXT_RISK_MODEL", "0") == "1"


def model_path() -> Path:
    return Path(os.environ.get("EXT_RISK_MODEL_PATH", str(DEFAULT_PATH)))


def train(df, quantile: float = 0.85):
    """df có các cột FEATURES và `actual` (phút tới điểm giao thực tế). Trả về dict model để lưu bằng joblib."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    m = HistGradientBoostingRegressor(loss="quantile", quantile=quantile, max_depth=3, max_iter=150,
                                      learning_rate=0.06, min_samples_leaf=20, random_state=0)
    m.fit(df[FEATURES], df["actual"])
    return {"model": m, "features": FEATURES, "quantile": quantile, "rows": int(len(df))}


def load() -> Optional[Dict[str, Any]]:
    path = model_path()
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    with _lock:
        hit = _cache.get(str(path))
        if hit and hit[0] == mtime:
            return hit[1]
        try:
            import joblib
            bundle = joblib.load(path)
        except Exception:  # noqa: BLE001 - file hỏng/khác phiên bản: dùng quy tắc cũ
            logger.exception("Không nạp được model rủi ro trễ: %s", path)
            return None
        _cache[str(path)] = (mtime, bundle)
        return bundle


def adjusted_level(legacy_level: str, *, eta_min: float, dist_km: float, speed_kmh: Optional[float], hour: float,
                   n_rem: int, slow_warning: bool, now, deadline) -> str:
    """Trả về mức rủi ro (on_time/at_risk/late). Không bật hoặc thiếu dữ liệu: giữ mức của hệ thống cũ."""
    if not enabled() or deadline is None or legacy_level == "late":
        return legacy_level
    bundle = load()
    if bundle is None:
        return legacy_level
    try:
        import pandas as pd
        row = pd.DataFrame([{"eta": eta_min, "dist": dist_km, "speed": -1.0 if speed_kmh is None else speed_kmh,
                             "hour": hour, "n_rem": n_rem, "warn_slow": int(slow_warning)}])[bundle["features"]]
        q_arrival = float(bundle["model"].predict(row)[0])
    except Exception:  # noqa: BLE001
        logger.exception("Dự báo phân vị thất bại, dùng quy tắc cũ")
        return legacy_level
    q_arrival = max(q_arrival, eta_min * 0.0)  # không âm
    return "at_risk" if now + timedelta(minutes=q_arrival) > deadline else "on_time"
