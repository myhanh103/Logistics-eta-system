import os
import threading
import time
import urllib.request
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.parse import urlsplit

DEFAULT_OSRM_BASE_URL = "https://router.project-osrm.org"
PUBLIC_DEMO_HOST = "router.project-osrm.org"
PUBLIC_DEMO_MIN_INTERVAL_S = 1.0
DEFAULT_TIMEOUT_S = 10.0
DEFAULT_MAX_ATTEMPTS = 2
USER_AGENT = "LogisticsETA-StudentProject/1.0 (github.com/myhanh103/Logistics-eta-system)"

_throttle_lock = threading.Lock()
_next_public_call = 0.0


_vehicle_type: ContextVar = ContextVar("osrm_vehicle_type", default=None)


@contextmanager
def vehicle_routing(vehicle_type):
    token = _vehicle_type.set(vehicle_type)
    try:
        yield
    finally:
        _vehicle_type.reset(token)


def motorbike_url() -> str:
    return os.getenv("OSRM_MOTORBIKE_URL", "").strip().replace("\\", "").rstrip("/")


def osrm_base_url() -> str:
    if _vehicle_type.get() == "MOTORBIKE" and motorbike_url():
        return motorbike_url()
    return os.getenv("OSRM_BASE_URL", DEFAULT_OSRM_BASE_URL).replace("\\", "").rstrip("/")


def osrm_timeout_s(default: float = DEFAULT_TIMEOUT_S) -> float:
    try:
        return float(os.environ.get("OSRM_TIMEOUT_S", default))
    except ValueError:
        return default


def osrm_service_url(service: str = "route", profile: str = "driving") -> str:
    return f"{osrm_base_url()}/{service}/v1/{profile}"


def osrm_max_attempts() -> int:
    try:
        return max(1, int(os.environ.get("OSRM_MAX_ATTEMPTS", DEFAULT_MAX_ATTEMPTS)))
    except ValueError:
        return DEFAULT_MAX_ATTEMPTS


def before_request(url: str) -> dict:
    global _next_public_call
    if urlsplit(url).hostname == PUBLIC_DEMO_HOST:
        with _throttle_lock:
            now = time.monotonic()
            slot = max(now, _next_public_call)
            _next_public_call = slot + PUBLIC_DEMO_MIN_INTERVAL_S
        if slot > now:
            time.sleep(slot - now)
    return {"User-Agent": USER_AGENT}


def osrm_urlopen(req: urllib.request.Request, timeout: float):
    for key, value in before_request(req.full_url).items():
        req.add_header(key, value)
    return urllib.request.urlopen(req, timeout=timeout)
