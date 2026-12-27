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


def osrm_timeout_s(default: float) -> float:
    """Thời gian chờ (giây) cho mỗi lần gọi OSRM. Đọc OSRM_TIMEOUT_S nếu có, không thì dùng `default`.

    Dùng để rút ngắn timeout khi biết trước OSRM sẽ không trả lời (vd. chế độ --offline của
    scripts/eval_delay_warning.py trỏ tới cổng chết): một số môi trường (Windows CI runner) không
    từ chối kết nối tới cổng đóng ngay lập tức như Linux mà treo tới gần hết timeout mặc định,
    khiến các vòng lặp gọi OSRM nhiều lần bị chậm/timeout dù bản thân logic không sai.
    """
    try:
        return float(os.environ.get("OSRM_TIMEOUT_S", default))
    except ValueError:
        return default


def osrm_service_url(service: str = "route", profile: str = "driving") -> str:
    """Ví dụ: osrm_service_url("table") -> http://127.0.0.1:5000/table/v1/driving"""
    return f"{osrm_base_url()}/{service}/v1/{profile}"
