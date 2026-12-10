"""
Bộ nhớ đệm (cache) cho các lần gọi OSRM /route trong cùng một tiến trình backend.

Thời gian OSRM chỉ phụ thuộc bản đồ, không đổi theo giờ, nên cùng một yêu cầu trong vài phút
trả về cùng kết quả. Cache giúp:
  - So sánh tuyến, tạo chuyến, phát lại chuyến không gọi lại OSRM cho cùng cặp điểm
  - Đỡ bị máy chủ OSRM công cộng giới hạn lượt gọi khi demo

Khóa cache: URL dịch vụ + tọa độ làm tròn 4 chữ số thập phân (~11 m) + tham số.
Chỉ lưu kết quả thành công (HTTP 200, code "Ok"). Cấu hình bằng biến môi trường:
  OSRM_CACHE_TTL_S   giây giữ một kết quả (mặc định 600; 0 = tắt cache, test dùng cách này)
  OSRM_CACHE_SIZE    số kết quả tối đa (mặc định 1000; đầy thì bỏ kết quả cũ nhất)
"""

from __future__ import annotations

import copy
import os
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple

import requests

_lock = threading.Lock()
_entries: "OrderedDict[Tuple, Tuple[float, Dict[str, Any]]]" = OrderedDict()
_stats = {"hits": 0, "misses": 0}


def _ttl_s() -> float:
    try:
        return float(os.environ.get("OSRM_CACHE_TTL_S", "600"))
    except ValueError:
        return 600.0


def _max_size() -> int:
    try:
        return max(1, int(os.environ.get("OSRM_CACHE_SIZE", "1000")))
    except ValueError:
        return 1000


def _round_coords(url: str) -> str:
    """.../route/v1/driving/106.70641,10.76912;... -> tọa độ làm tròn 4 chữ số."""
    base, _, coords = url.rpartition("/")
    try:
        parts = [",".join(f"{float(v):.4f}" for v in p.split(",")) for p in coords.split(";")]
    except ValueError:
        return url
    return f"{base}/{';'.join(parts)}"


def cache_key(url: str, params: Optional[Dict[str, Any]]) -> Tuple:
    return (_round_coords(url), tuple(sorted((params or {}).items())))


def osrm_get(url: str, params: Optional[Dict[str, Any]] = None, timeout: float = 10) -> Tuple[int, Any]:
    """
    Gọi OSRM (GET) có cache. Trả về (mã HTTP, JSON đã parse hoặc None).
    Lỗi mạng (requests.RequestException) và JSON hỏng (ValueError) được ném ra như requests.get.
    """
    ttl = _ttl_s()
    key = cache_key(url, params)
    if ttl > 0:
        with _lock:
            hit = _entries.get(key)
            if hit and time.monotonic() - hit[0] < ttl:
                _entries.move_to_end(key)
                _stats["hits"] += 1
                return 200, copy.deepcopy(hit[1])   # bản sao: nơi gọi sửa cũng không hỏng cache
            _stats["misses"] += 1

    response = requests.get(url, params=params, timeout=timeout)
    if response.status_code != 200:
        return response.status_code, None
    data = response.json()

    if ttl > 0 and isinstance(data, dict) and data.get("code") == "Ok":
        with _lock:
            _entries[key] = (time.monotonic(), copy.deepcopy(data))
            _entries.move_to_end(key)
            while len(_entries) > _max_size():
                _entries.popitem(last=False)
    return 200, data


def clear() -> None:
    with _lock:
        _entries.clear()
        _stats.update(hits=0, misses=0)


def stats() -> Dict[str, int]:
    with _lock:
        return {"size": len(_entries), **_stats}
