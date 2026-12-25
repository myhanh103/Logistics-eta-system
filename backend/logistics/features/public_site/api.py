from fastapi import APIRouter, Depends

from logistics.core.db import ExtDB
from logistics.features.public_site import public_info
from logistics.core.deps import db_dep

router = APIRouter()


@router.get("/public/info", summary="Số liệu tổng, liên hệ và mạng xã hội cho trang giới thiệu")
def info(db: ExtDB = Depends(db_dep)):
    return public_info.read(db)
