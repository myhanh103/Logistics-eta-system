from typing import Optional

from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError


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


FAIL_REASONS = {
    "CUSTOMER_UNAVAILABLE": "Khách vắng nhà", "WRONG_ADDRESS": "Sai địa chỉ", "REFUSED": "Khách từ chối nhận",
    "DAMAGED": "Hàng hư hỏng", "OTHER": "Lý do khác",
}


RELEASABLE = {"ASSIGNED", "IN_DELIVERY"}


def set_order_status(db: ExtDB, order_id: int, new: str, actor: Optional[int], note: Optional[str] = None,
                     reason_code: Optional[str] = None) -> None:
    order = db.one("SELECT status FROM orders WHERE order_id = ?", (order_id,))
    if not order:
        raise ExtError(404, "Không tìm thấy đơn hàng")
    if new not in TRANSITIONS.get(order["status"], set()):
        raise ExtError(409, f"Không thể chuyển đơn từ '{ORDER_LABELS[order['status']]}' sang '{ORDER_LABELS[new]}'")
    _write_status(db, order_id, new, actor, note, reason_code)


def release_order(db: ExtDB, order_id: int, actor: Optional[int], note: str) -> None:
    order = db.one("SELECT status FROM orders WHERE order_id = ?", (order_id,))
    if not order:
        raise ExtError(404, "Không tìm thấy đơn hàng")
    if order["status"] not in RELEASABLE:
        raise ExtError(409, f"Không thể trả đơn '{ORDER_LABELS[order['status']]}' về chờ phân công")
    _write_status(db, order_id, "CONFIRMED", actor, note)


def reopen_failed_order(db: ExtDB, order_id: int, actor: Optional[int], note: str) -> None:
    order = db.one("SELECT status FROM orders WHERE order_id = ?", (order_id,))
    if not order:
        raise ExtError(404, "Không tìm thấy đơn hàng")
    if order["status"] != "FAILED":
        raise ExtError(409, f"Chỉ giao lại được đơn '{ORDER_LABELS['FAILED']}', đơn này đang '{ORDER_LABELS[order['status']]}'")
    _write_status(db, order_id, "CONFIRMED", actor, note)


def _write_status(db: ExtDB, order_id: int, new: str, actor: Optional[int], note: Optional[str],
                  reason_code: Optional[str] = None) -> None:
    ts = now_iso()
    db.execute("UPDATE orders SET status = ?, updated_at = ? WHERE order_id = ?", (new, ts, order_id))
    db.execute(
        "INSERT INTO delivery_progress(order_id, status, note, actor_user_id, created_at, reason_code) VALUES (?,?,?,?,?,?)",
        (order_id, new, note, actor, ts, reason_code),
    )
