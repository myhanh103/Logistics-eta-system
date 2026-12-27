"""Chống xử lý trùng khi client gửi lại cùng một yêu cầu (mất mạng, bấm nút 2 lần, shipper gửi lại GPS...).

Client tự chọn một chuỗi bất kỳ gửi trong header "Idempotency-Key". Với cùng (scope, key, user),
chỉ lần gửi đầu tiên mới thực sự xử lý; những lần gửi lại sau chỉ cần tra lại kết quả đã lưu,
không tạo bản ghi mới / không gọi lại logic nghiệp vụ.

scope dùng để tách theo từng loại thao tác, ví dụ "create_order" hoặc "gps:<route_id>" — cùng một
key nhưng khác scope thì không bị coi là trùng nhau.
"""

from __future__ import annotations

from typing import Optional

from ..core.db import ExtDB, now_iso


def get_existing(db: ExtDB, scope: str, key: str, user_id: int) -> Optional[int]:
    """Trả về resource_id đã lưu nếu (scope, key, user) đã từng xử lý, None nếu chưa."""
    row = db.one(
        "SELECT resource_id FROM idempotency_keys WHERE scope = ? AND key = ? AND user_id = ?",
        (scope, key, user_id),
    )
    return row["resource_id"] if row else None


def remember(db: ExtDB, scope: str, key: str, user_id: int, resource_id: Optional[int]) -> None:
    """Ghi nhớ rằng (scope, key, user) đã xử lý xong, ứng với resource_id (vd. order_id)."""
    db.execute(
        "INSERT OR IGNORE INTO idempotency_keys(scope, key, user_id, resource_id, created_at) "
        "VALUES (?,?,?,?,?)",
        (scope, key, user_id, resource_id, now_iso()),
    )
