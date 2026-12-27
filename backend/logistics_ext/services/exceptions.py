"""Quản lý sự cố thống nhất (audit 12/2026): thay vì chỉ có delay_alerts (riêng trễ hạn), đây là
một luồng chung cho các sự cố vận hành khác mà bảng audit yêu cầu: xe hỏng, mất tín hiệu GPS, sai
địa chỉ, khách không có nhà, vượt tải trọng, lỡ khung giờ giao. Mỗi sự cố được ghi nhận vào bảng
exceptions, cập nhật trạng thái liên quan nếu cần, báo nhân viên, và với một số loại (xe hỏng) còn
kích hoạt đánh giá tính lại tuyến ngay (xem services/reopt.py, forced_trigger).

Phạm vi: đây KHÔNG tự động đổi xe hay huỷ tuyến — chỉ ghi nhận sự cố + báo + (nếu phù hợp) đề xuất
tính lại thứ tự giao cho các điểm còn lại trên CÙNG xe. Đổi hẳn sang xe khác khi xe hỏng là quyết
định điều phối, nhân viên thực hiện thủ công (gán shipper/xe khác cho các đơn còn lại) sau khi
thấy cảnh báo — không có đủ thông tin (xe nào đang rảnh, ai đang ở gần) để tự động hoá an toàn."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from ..core.db import ExtDB, now_iso
from ..core.errors import ExtError
from . import audit
from . import reopt as reopt_service
from .notifications import notify_staff
from .routes import get_route

logger = logging.getLogger("logistics_ext")

CATEGORIES = (
    "VEHICLE_BREAKDOWN", "GPS_LOST", "WRONG_ADDRESS", "CUSTOMER_UNAVAILABLE",
    "CAPACITY_VIOLATION", "MISSED_WINDOW", "OTHER",
)

_LABELS = {
    "VEHICLE_BREAKDOWN": "Xe hỏng",
    "GPS_LOST": "Mất tín hiệu GPS",
    "WRONG_ADDRESS": "Sai địa chỉ giao",
    "CUSTOMER_UNAVAILABLE": "Khách không có nhà",
    "CAPACITY_VIOLATION": "Vượt tải trọng",
    "MISSED_WINDOW": "Lỡ khung giờ giao",
    "OTHER": "Khác",
}


def _row_or_404(db: ExtDB, exception_id: int) -> Dict[str, Any]:
    row = db.one("SELECT * FROM exceptions WHERE exception_id = ?", (exception_id,))
    if not row:
        raise ExtError(404, "Không tìm thấy sự cố")
    return row


def report_exception(db: ExtDB, user: Dict[str, Any], route_id: int, *, category: str,
                     order_id: Optional[int] = None, note: Optional[str] = None) -> Dict[str, Any]:
    if category not in CATEGORIES:
        raise ExtError(422, f"Loại sự cố không hợp lệ: {category}")
    route = get_route(db, route_id, with_live=False)
    if user["role"] == "shipper" and route["shipper_user_id"] != user["user_id"]:
        raise ExtError(403, "Tuyến này không thuộc về bạn")
    if route["status"] not in ("PLANNED", "IN_PROGRESS"):
        raise ExtError(409, "Tuyến đã kết thúc hoặc đã huỷ, không thể báo sự cố")
    if order_id is not None and not any(s["order_id"] == order_id for s in route["stops"]):
        raise ExtError(404, "Đơn này không thuộc tuyến")

    with db.tx():
        exception_id = db.execute(
            "INSERT INTO exceptions(route_id, order_id, category, note, created_by, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (route_id, order_id, category, note, user["user_id"], now_iso()),
        ).lastrowid
        label = _LABELS[category]
        text = f"Tuyến #{route_id}: {label}" + (f" — {note}" if note else "")
        notify_staff(db, "EXCEPTION_REPORTED", f"Sự cố: {label}", text, order_id)
        audit.record(db, user["user_id"], "EXCEPTION_REPORTED", "exception", exception_id,
                    f"Tuyến #{route_id}: {label}")

        if category == "VEHICLE_BREAKDOWN":
            # route["vehicle_id"] là mã xe tự khai (shippers.vehicle_id), không phải xe thật của
            # Fleet management (vehicles.vehicle_id) — chỉ đánh dấu MAINTENANCE khi shipper đang
            # gán một xe thật (vehicles.assigned_shipper_id), không phải lúc nào cũng có. Cập nhật
            # trực tiếp (không gọi vehicles.update_vehicle, vốn tự mở db.tx() riêng — không lồng
            # được giao dịch SQLite của ExtDB) để vẫn nằm trong cùng giao dịch với bản ghi sự cố.
            db.execute(
                "UPDATE vehicles SET status = 'MAINTENANCE' WHERE assigned_shipper_id = "
                "(SELECT shipper_id FROM routes WHERE route_id = ?)", (route_id,))

    if category == "VEHICLE_BREAKDOWN" and route["status"] == "IN_PROGRESS":
        # Xe hỏng giữa đường luôn đáng xem lại các điểm còn lại ngay, không chờ late/at_risk/
        # off_route (xem services/reopt.py: forced_trigger bỏ qua các điều kiện đó, vẫn giữ kiểm
        # tra khả thi). Không chặn việc ghi nhận sự cố nếu bước đánh giá lỗi (vd. OSRM chập chờn).
        try:
            reopt_service.evaluate_and_maybe_suggest(db, get_route(db, route_id), forced_trigger="vehicle_breakdown")
        except Exception:
            logger.exception("Đánh giá tính lại tuyến sau sự cố xe hỏng thất bại (tuyến %s)", route_id)

    return _row_or_404(db, exception_id)


def resolve_exception(db: ExtDB, user: Dict[str, Any], exception_id: int) -> Dict[str, Any]:
    row = _row_or_404(db, exception_id)
    if row["status"] != "OPEN":
        raise ExtError(409, "Sự cố đã được xử lý")
    with db.tx():
        db.execute("UPDATE exceptions SET status = 'RESOLVED', resolved_at = ?, resolved_by = ? "
                  "WHERE exception_id = ?", (now_iso(), user["user_id"], exception_id))
        audit.record(db, user["user_id"], "EXCEPTION_RESOLVED", "exception", exception_id)
    return _row_or_404(db, exception_id)


def list_exceptions(db: ExtDB, user: Dict[str, Any], route_id: Optional[int] = None,
                    status: Optional[str] = None) -> List[Dict[str, Any]]:
    clauses, params = [], []
    if route_id is not None:
        clauses.append("e.route_id = ?")
        params.append(route_id)
    if status is not None:
        clauses.append("e.status = ?")
        params.append(status)
    if user["role"] == "shipper":
        clauses.append("r.shipper_id = (SELECT shipper_id FROM shippers WHERE user_id = ?)")
        params.append(user["user_id"])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return db.all(
        f"SELECT e.* FROM exceptions e JOIN routes r ON r.route_id = e.route_id {where} "
        "ORDER BY e.exception_id DESC", tuple(params))
