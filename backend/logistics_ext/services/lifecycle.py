"""Vòng đời đơn hàng: bảng chuyển trạng thái hợp lệ và ghi lịch sử (delivery_progress)."""

from typing import Optional

from ..core.db import ExtDB, now_iso
from ..core.errors import ExtError


ORDER_LABELS = {
    "NEW": "Mới tạo", "CONFIRMED": "Đã xác nhận", "ASSIGNED": "Đã phân công", "IN_DELIVERY": "Đang giao",
    "DELIVERED": "Giao thành công", "FAILED": "Giao thất bại", "CANCELLED": "Đã hủy",
}


TRANSITIONS = {
    "NEW": {"CONFIRMED", "CANCELLED"},
    "CONFIRMED": {"ASSIGNED", "CANCELLED"},
    "ASSIGNED": {"IN_DELIVERY", "CANCELLED"},
    "IN_DELIVERY": {"DELIVERED", "FAILED"},
    "DELIVERED": set(), "FAILED": set(), "CANCELLED": set(),
}


def set_order_status(db: ExtDB, order_id: int, new: str, actor: Optional[int], note: Optional[str] = None) -> None:
    order = db.one("SELECT status FROM orders WHERE order_id = ?", (order_id,))
    if not order:
        raise ExtError(404, "Không tìm thấy đơn hàng")
    if new not in TRANSITIONS.get(order["status"], set()):
        raise ExtError(409, f"Không thể chuyển đơn từ '{ORDER_LABELS[order['status']]}' sang '{ORDER_LABELS[new]}'")
    ts = now_iso()
    db.execute("UPDATE orders SET status = ?, updated_at = ? WHERE order_id = ?", (new, ts, order_id))
    db.execute(
        "INSERT INTO delivery_progress(order_id, status, note, actor_user_id, created_at) VALUES (?,?,?,?,?)",
        (order_id, new, note, actor, ts),
    )
