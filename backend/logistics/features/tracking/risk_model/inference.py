import logging
from datetime import timedelta
from typing import Optional

logger = logging.getLogger(__name__)


def adjusted_level(legacy_level: str, *, eta_min: float, dist_km: float, speed_kmh: Optional[float],
                   hour: float, n_rem: int, slow_warning: bool, now, deadline,
                   history_features: Optional[dict] = None) -> str:
    from logistics.features.tracking import risk_model as _pkg
    from logistics.features.tracking.eta_gateway import AT_RISK_BUFFER_MIN
    from logistics.features.tracking.risk_model.preprocessing import build_feature_row

    if not _pkg.enabled() or deadline is None or legacy_level == "late":
        return legacy_level
    bundle = _pkg.load()
    if bundle is None:
        return legacy_level
    try:
        row = build_feature_row(eta_min=eta_min, dist_km=dist_km, speed_kmh=speed_kmh, hour=hour,
                                n_rem=n_rem, slow_warning=slow_warning, features=bundle["features"],
                                history_features=history_features)
        q_arrival = float(bundle["model"].predict(row)[0])
    except Exception:  # noqa: BLE001
        logger.exception("Dự báo phân vị thất bại, dùng quy tắc cũ")
        return legacy_level
    q_arrival = max(q_arrival, eta_min * 0.0)
    return "at_risk" if now + timedelta(minutes=q_arrival + AT_RISK_BUFFER_MIN) > deadline else "on_time"
