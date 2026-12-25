from typing import Optional

from fastapi import APIRouter, Depends

from logistics.core.db import ExtDB
from logistics.features.audit_log import audit_service
from logistics.core.deps import STAFF, db_dep, require

router = APIRouter()


@router.get("/audit-log", summary="Nhật ký hành động (ai làm gì, trên thực thể nào, khi nào)")
def list_audit_log(entity_type: Optional[str] = None, entity_id: Optional[int] = None,
                   actor_user_id: Optional[int] = None, actor: Optional[str] = None,
                   before_id: Optional[int] = None, limit: int = 200,
                   user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return audit_service.list_entries(db, entity_type=entity_type, entity_id=entity_id,
                                      actor_user_id=actor_user_id, actor=actor, before_id=before_id, limit=limit)
