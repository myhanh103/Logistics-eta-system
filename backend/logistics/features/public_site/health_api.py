from fastapi import APIRouter, Depends, Response

from logistics.core.db import ExtDB
from logistics.features.public_site import health as health_service
from logistics.core.deps import db_dep

router = APIRouter()


@router.get("/health", summary="Kiểm tra tình trạng hệ thống (DB, hàng đợi thông báo, model rủi ro trễ)")
def health(response: Response, db: ExtDB = Depends(db_dep)):
    result = health_service.check(db)
    if result["status"] != "ok":
        response.status_code = 503
    return result
