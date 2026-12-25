from math import asin, cos, hypot, radians, sin, sqrt
from typing import Tuple

EARTH_RADIUS_KM = 6371.0088
METERS_PER_DEGREE = 111000.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return EARTH_RADIUS_KM * 2 * asin(sqrt(a))


def distance_to_segment_m(p: Tuple[float, float], a: Tuple[float, float],
                          b: Tuple[float, float]) -> float:
    k = cos(radians((a[0] + b[0]) / 2.0))

    def xy(c):
        return (c[1] * k * METERS_PER_DEGREE, c[0] * METERS_PER_DEGREE)

    px, py = xy(p)
    ax, ay = xy(a)
    bx, by = xy(b)
    dx, dy = bx - ax, by - ay
    seg = dx * dx + dy * dy
    t = 0.0 if seg == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg))
    return hypot(px - (ax + t * dx), py - (ay + t * dy))
