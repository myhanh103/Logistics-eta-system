import math
from datetime import datetime
from typing import Iterable, Optional, Sequence, Tuple

BASE_FEATURES = ["eta", "dist", "speed", "hour", "n_rem", "warn_slow"]
GPS_HISTORY_FEATURES = ["stationary_min", "speed_5m_kmh", "off_route_m"]
FEATURES = BASE_FEATURES + GPS_HISTORY_FEATURES

STATIONARY_RADIUS_M = 40.0
SPEED_WINDOW_S = 300.0


def _m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    k = math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot((lat2 - lat1) * 111320.0, (lon2 - lon1) * 111320.0 * k)


def _dist_to_polyline_m(lat: float, lon: float, pts: Sequence[Tuple[float, float]]) -> float:
    if len(pts) < 2:
        return float("nan")
    k = math.cos(math.radians(lat))
    px, py = lon * k * 111320.0, lat * 111320.0
    best = float("inf")
    for (alat, alon), (blat, blon) in zip(pts, pts[1:]):
        ax, ay = alon * k * 111320.0, alat * 111320.0
        bx, by = blon * k * 111320.0, blat * 111320.0
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
        best = min(best, math.hypot(px - (ax + t * dx), py - (ay + t * dy)))
    return best


def gps_history_features(history: Iterable[Tuple[datetime, float, float]], lat: float, lon: float, now: datetime,
                         planned: Optional[Sequence[Tuple[float, float]]] = None) -> dict:
    hist = list(history)
    stationary_s = 0.0
    for t, la, lo in reversed(hist):
        if _m(lat, lon, la, lo) > STATIONARY_RADIUS_M:
            break
        stationary_s = (now - t).total_seconds()
    speed_5m = float("nan")
    if hist:
        back = next((h for h in reversed(hist) if (now - h[0]).total_seconds() >= SPEED_WINDOW_S), hist[0])
        span = (now - back[0]).total_seconds()
        if span > 0:
            speed_5m = _m(back[1], back[2], lat, lon) / span * 3.6
    return {
        "stationary_min": max(0.0, stationary_s) / 60.0,
        "speed_5m_kmh": speed_5m,
        "off_route_m": _dist_to_polyline_m(lat, lon, planned) if planned else float("nan"),
    }


def build_feature_row(*, eta_min: float, dist_km: float, speed_kmh: Optional[float], hour: float,
                      n_rem: int, slow_warning: bool, features: Sequence[str] = FEATURES,
                      history_features: Optional[dict] = None):
    import pandas as pd

    extra = {k: float("nan") for k in GPS_HISTORY_FEATURES}
    extra.update(history_features or {})
    return pd.DataFrame([{
        "eta": eta_min, "dist": dist_km, "speed": -1.0 if speed_kmh is None else speed_kmh,
        "hour": hour, "n_rem": n_rem, "warn_slow": int(slow_warning), **extra,
    }])[list(features)]
