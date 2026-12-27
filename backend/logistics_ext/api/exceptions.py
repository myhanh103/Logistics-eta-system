"""Quản lý sự cố thống nhất: xe hỏng, mất GPS, sai địa chỉ, khách vắng, vượt tải trọng, lỡ khung
giờ... (xem services/exceptions.py). Shipper báo sự cố trên tuyến của mình; nhân viên/quản trị
xem tất cả và đánh dấu đã xử lý."""

from typing import Optional

from fastapi import APIRouter, Depends

from ..core.db import ExtDB
from ..schemas.exceptions import ExceptionIn
from ..services import exceptions as exceptions_service
from .deps import STAFF, db_dep, guard, require

router = APIRouter()


@router.post("/routes/{route_id}/exceptions", status_code=201, summary="Báo sự cố trên một tuyến")
def report_exception(route_id: int, body: ExceptionIn, user=Depends(require(*STAFF, "shipper")),
                     db: ExtDB = Depends(db_dep)):
    return guard(exceptions_service.report_exception, db, user, route_id, category=body.category,
                order_id=body.order_id, note=body.note)


@router.get("/exceptions", summary="Danh sách sự cố (shipper chỉ thấy tuyến của mình)")
def list_exceptions(route_id: Optional[int] = None, status: Optional[str] = None,
                    user=Depends(require(*STAFF, "shipper")), db: ExtDB = Depends(db_dep)):
    return guard(exceptions_service.list_exceptions, db, user, route_id, status)


@router.post("/exceptions/{exception_id}/resolve", summary="Đánh dấu sự cố đã xử lý")
def resolve_exception(exception_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(exceptions_service.resolve_exception, db, user, exception_id)
