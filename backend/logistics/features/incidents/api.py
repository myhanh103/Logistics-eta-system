from typing import Optional

from fastapi import APIRouter, Depends

from logistics.core.db import ExtDB
from logistics.features.incidents.schemas import ExceptionIn
from logistics.features.incidents import exceptions_service
from logistics.core.deps import STAFF, db_dep, guard, require
from logistics.features.dispatch.triggers import guard_then_dispatch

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
    return guard_then_dispatch(exceptions_service.resolve_exception, db, user, exception_id)
