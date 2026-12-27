"""Smart Logs backend.

Đưa gốc repo (chứa eta_model/, osm/) và backend/src (thuật toán của Người 4) vào
sys.path để `from eta_model.inference ...`, `from osm.routing ...` và
`from route_selector ...` chạy được dù khởi động từ thư mục nào.
"""
import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[1]
for _p in (_BACKEND_DIR.parent, _BACKEND_DIR / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


def _load_env_file(path: Path) -> None:
    """Đọc backend/.env (KEY=VALUE mỗi dòng). Biến đã đặt sẵn trong môi trường được giữ nguyên."""
    import os

    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file(_BACKEND_DIR / ".env")
