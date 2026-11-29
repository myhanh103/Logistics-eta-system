"""Smart Logs backend.

Đưa gốc repo (chứa ml/, osm/) và backend/src (thuật toán của Người 4) vào
sys.path để `from ml.inference ...`, `from osm.routing ...` và
`from route_selector ...` chạy được dù khởi động từ thư mục nào.
"""
import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[1]
for _p in (_BACKEND_DIR.parent, _BACKEND_DIR / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
