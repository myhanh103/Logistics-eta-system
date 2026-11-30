"""
Địa chỉ máy chủ OSRM dùng chung cho cả repo.

Mặc định dùng máy chủ demo công cộng (router.project-osrm.org). Máy chủ này giới hạn
lượt gọi và có thể chậm/ngừng bất cứ lúc nào, nên khi demo hãy chạy OSRM riêng
(xem osrm/README.md) rồi đặt biến môi trường:

    OSRM_BASE_URL=http://127.0.0.1:5000

Biến này cũng được backend/app/services/osrm_client.py (API multistop) đọc.
"""

import os

DEFAULT_OSRM_BASE_URL = "https://router.project-osrm.org"


def osrm_base_url() -> str:
    """Đọc mỗi lần gọi để đổi biến môi trường không cần khởi động lại code import sẵn."""
    return os.getenv("OSRM_BASE_URL", DEFAULT_OSRM_BASE_URL).replace("\\", "").rstrip("/")


def osrm_service_url(service: str = "route", profile: str = "driving") -> str:
    """Ví dụ: osrm_service_url("table") -> http://127.0.0.1:5000/table/v1/driving"""
    return f"{osrm_base_url()}/{service}/v1/{profile}"
