"""Nhật ký hành động (xem services/audit.py). Chỉ nhân viên/quản trị xem được — đây là công cụ
giám sát nội bộ, không phải thứ shipper/khách hàng cần thấy."""

from typing import Optional

from fastapi import APIRouter, Depends

from ..core.db import ExtDB
from ..services import audit as audit_service
from .deps import STAFF, db_dep, require

router = APIRouter()


@router.get("/audit-log", summary="Nhật ký hành động (ai làm gì, trên thực thể nào, khi nào)")
def list_audit_log(entity_type: Optional[str] = None, entity_id: Optional[int] = None,
                   actor_user_id: Optional[int] = None, limit: int = 200,
                   user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return audit_service.list_entries(db, entity_type=entity_type, entity_id=entity_id,
                                      actor_user_id=actor_user_id, limit=limit)
