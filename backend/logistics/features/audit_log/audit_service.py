from __future__ import annotations

from typing import Any, Dict, List, Optional

from logistics.core.db import ExtDB, now_iso


FIELD_LABELS = {"full_name": "họ tên", "phone": "điện thoại", "vehicle_id": "mã xe", "shift_hours": "giờ làm", "plate_number": "biển số",
                "vehicle_type": "loại xe", "capacity_kg": "tải trọng", "status": "trạng thái", "note": "ghi chú", "name": "tên",
                "vehicle_types": "loại xe", "radius_m": "bán kính", "center_lat": "vĩ độ", "center_lng": "kinh độ", "lat": "vĩ độ",
                "lng": "kinh độ", "delivery_address": "địa chỉ giao", "deadline": "hạn giao", "ready_at": "nhận từ"}


def changes(**fields: Any) -> str:
    return ", ".join(f"{FIELD_LABELS.get(k, k)}: {v}" for k, v in fields.items() if v is not None) or "không đổi gì"


def record(db: ExtDB, actor_user_id: Optional[int], action: str, entity_type: str,
          entity_id: Optional[int] = None, detail: Optional[str] = None) -> None:
    db.execute(
        "INSERT INTO audit_log(actor_user_id, action, entity_type, entity_id, detail, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (actor_user_id, action, entity_type, entity_id, detail, now_iso()),
    )


def list_entries(db: ExtDB, *, entity_type: Optional[str] = None, entity_id: Optional[int] = None,
                 actor_user_id: Optional[int] = None, actor: Optional[str] = None, before_id: Optional[int] = None,
                 limit: int = 200) -> List[Dict[str, Any]]:
    clauses, params = [], []
    for column, value in (("a.entity_type = ?", entity_type), ("a.entity_id = ?", entity_id), ("a.actor_user_id = ?", actor_user_id),
                          ("a.audit_id < ?", before_id)):
        if value is not None:
            clauses.append(column)
            params.append(value)
    if actor and actor.strip():
        clauses.append("(instr(lower_vi(u.full_name), ?) OR instr(u.username, ?))")
        params += [actor.strip().lower()] * 2
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(limit, 1000)))
    return db.all(f"SELECT a.*, u.full_name AS actor_name, u.username AS actor_username FROM audit_log a "
                  f"LEFT JOIN users u ON u.user_id = a.actor_user_id {where} ORDER BY a.audit_id DESC LIMIT ?", tuple(params))
