from __future__ import annotations

import copy
import os
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple

import requests

from logistics.features.routing.osrm_config import before_request, osrm_timeout_s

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
    base, _, coords = url.rpartition("/")
    try:
        parts = [",".join(f"{float(v):.4f}" for v in p.split(",")) for p in coords.split(";")]
    except ValueError:
        return url
    return f"{base}/{';'.join(parts)}"


def cache_key(url: str, params: Optional[Dict[str, Any]]) -> Tuple:
    return (_round_coords(url), tuple(sorted((params or {}).items())))


def osrm_get(url: str, params: Optional[Dict[str, Any]] = None, timeout: Optional[float] = None) -> Tuple[int, Any]:
    ttl = _ttl_s()
    key = cache_key(url, params)
    if ttl > 0:
        with _lock:
            hit = _entries.get(key)
            if hit and time.monotonic() - hit[0] < ttl:
                _entries.move_to_end(key)
                _stats["hits"] += 1
                return 200, copy.deepcopy(hit[1])
            _stats["misses"] += 1

    response = requests.get(url, params=params, timeout=timeout or osrm_timeout_s(), headers=before_request(url))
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
