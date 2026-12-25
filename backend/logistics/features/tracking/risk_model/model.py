import logging
import threading
from typing import Any, Dict, Optional

from logistics.features.tracking.risk_model import data as risk_data
from logistics.features.tracking.risk_model.preprocessing import FEATURES

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_cache: Dict[str, Any] = {}


def train(df, quantile: float = 0.85):
    from sklearn.ensemble import HistGradientBoostingRegressor
    m = HistGradientBoostingRegressor(loss="quantile", quantile=quantile, max_depth=3, max_iter=150,
                                      learning_rate=0.06, min_samples_leaf=20, random_state=0)
    m.fit(df[FEATURES], df["actual"])
    return {"model": m, "features": FEATURES, "quantile": quantile, "rows": int(len(df))}


def load() -> Optional[Dict[str, Any]]:
    path = risk_data.model_path()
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
        except Exception:  # noqa: BLE001
            logger.exception("Không nạp được model rủi ro trễ: %s", path)
            return None
        _cache[str(path)] = (mtime, bundle)
        return bundle
