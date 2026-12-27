"""Nhật ký hành động (audit 12/2026, Phase 3: Security — Audit logs). Trước PR này, bảng gần
nhất có thể gọi là "audit" là idempotency_keys — nhưng đó là cơ chế chống gửi trùng, không ghi
lại AI đã làm GÌ. record() ghi một dòng (ai, hành động gì, trên thực thể nào, khi nào) — không tự
mở db.tx() (giống set_order_status của services/lifecycle.py) để gọi được từ bên trong giao dịch
của hàm gọi nó, không tách rời khỏi hành động đang ghi nhận.

v1 này áp dụng cho các hành động đã có sẵn actor_user_id trong chữ ký hàm (không đổi signature
thêm tham số mới cho hàm khác, giữ PR gọn): tạo tuyến, duyệt/từ chối đề xuất tính lại tuyến, báo/
xử lý sự cố. Fleet (vehicles.py) và khu vực cấm (zones.py) hiện chưa nhận actor_user_id ở tầng
service — thêm actor log cho hai nơi đó để lại cho một đợt sau (cần thêm tham số, rà theo mọi nơi
gọi, không làm vội trong cùng PR này)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..core.db import ExtDB, now_iso


def record(db: ExtDB, actor_user_id: Optional[int], action: str, entity_type: str,
          entity_id: Optional[int] = None, detail: Optional[str] = None) -> None:
    db.execute(
        "INSERT INTO audit_log(actor_user_id, action, entity_type, entity_id, detail, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (actor_user_id, action, entity_type, entity_id, detail, now_iso()),
    )


def list_entries(db: ExtDB, *, entity_type: Optional[str] = None, entity_id: Optional[int] = None,
                 actor_user_id: Optional[int] = None, limit: int = 200) -> List[Dict[str, Any]]:
    clauses, params = [], []
    if entity_type is not None:
        clauses.append("entity_type = ?")
        params.append(entity_type)
    if entity_id is not None:
        clauses.append("entity_id = ?")
        params.append(entity_id)
    if actor_user_id is not None:
        clauses.append("actor_user_id = ?")
        params.append(actor_user_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    limit = max(1, min(limit, 1000))
    params.append(limit)
    return db.all(f"SELECT * FROM audit_log {where} ORDER BY audit_id DESC LIMIT ?", tuple(params))
