"""Re-export OSRM client từ backend/src/osrm_client.py để tránh trùng lặp code."""
import osrm_client as _impl
from osrm_client import *  # noqa: F401, F403

__all__ = [name for name in dir(_impl) if not name.startswith("__")]
