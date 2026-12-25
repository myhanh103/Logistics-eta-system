from __future__ import annotations

import os
import threading
import time
from collections import defaultdict
from typing import Dict, List, Tuple

from logistics.core.errors import ExtError


def _parse_limit(env_name: str, default: str) -> Tuple[int, float]:
    raw = os.environ.get(env_name, default)
    try:
        count_s, window_s = raw.split("/")
        count, window = int(count_s), float(window_s)
        if count <= 0 or window <= 0:
            raise ValueError
        return count, window
    except (ValueError, AttributeError):
        count_s, window_s = default.split("/")
        return int(count_s), float(window_s)


class RateLimiter:
    def __init__(self, limit: int, window_s: float):
        self.limit = limit
        self.window_s = window_s
        self._lock = threading.Lock()
        self._hits: Dict[str, List[float]] = defaultdict(list)

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            cutoff = now - self.window_s
            while hits and hits[0] < cutoff:
                hits.pop(0)
            if len(hits) >= self.limit:
                retry_after = max(0, hits[0] + self.window_s - now)
                raise ExtError(429, f"Quá nhiều yêu cầu, thử lại sau {retry_after:.0f} giây")
            hits.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


_login_count, _login_window = _parse_limit("EXT_RATE_LIMIT_LOGIN", "5/60")
_gps_count, _gps_window = _parse_limit("EXT_RATE_LIMIT_GPS", "30/10")

login_limiter = RateLimiter(_login_count, _login_window)
gps_limiter = RateLimiter(_gps_count, _gps_window)
geocode_limiter = RateLimiter(*_parse_limit("EXT_RATE_LIMIT_GEOCODE", "30/60"))
place_limiter = RateLimiter(60, 60)
code_limiter = RateLimiter(5, 900)
