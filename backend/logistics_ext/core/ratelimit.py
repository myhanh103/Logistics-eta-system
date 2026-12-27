"""Giới hạn số request trong một khoảng thời gian (fixed window), lưu trong bộ nhớ tiến trình.

Dùng cho các endpoint nhạy cảm:
  - đăng nhập: chống dò mật khẩu (brute-force) bằng cách gửi liên tục nhiều lần
  - gửi GPS: chống shipper (hoặc lỗi client) gửi dồn dập quá mức bình thường

Cấu hình qua biến môi trường, dạng "<số lần>/<số giây>":
  EXT_RATE_LIMIT_LOGIN  mặc định "5/60"  (5 lần đăng nhập mỗi 60 giây cho mỗi địa chỉ IP)
  EXT_RATE_LIMIT_GPS    mặc định "30/10" (30 lần gửi GPS mỗi 10 giây cho mỗi shipper)

Đây là bộ đếm đơn giản theo tiến trình (không dùng Redis) — phù hợp với một backend chạy 1 tiến
trình; nếu triển khai nhiều instance phía sau load balancer thì cần chuyển sang bộ đếm dùng chung
(Redis) để giới hạn đúng trên toàn hệ thống.
"""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict
from typing import Dict, List, Tuple

from .errors import ExtError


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
    """Giới hạn kiểu fixed-window theo khóa bất kỳ (vd. địa chỉ IP hoặc user_id)."""

    def __init__(self, limit: int, window_s: float):
        self.limit = limit
        self.window_s = window_s
        self._lock = threading.Lock()
        self._hits: Dict[str, List[float]] = defaultdict(list)

    def check(self, key: str) -> None:
        """Ném ExtError(429) nếu khóa này đã vượt quá giới hạn trong cửa sổ thời gian hiện tại."""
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
        """Xoá toàn bộ bộ đếm — dùng trong test để các test không ảnh hưởng lẫn nhau."""
        with self._lock:
            self._hits.clear()


_login_count, _login_window = _parse_limit("EXT_RATE_LIMIT_LOGIN", "5/60")
_gps_count, _gps_window = _parse_limit("EXT_RATE_LIMIT_GPS", "30/10")

login_limiter = RateLimiter(_login_count, _login_window)
gps_limiter = RateLimiter(_gps_count, _gps_window)
