"""Đề xuất tính lại thứ tự giao khi có rủi ro trễ (xem services/reopt.py). Được tạo tự động sau
mỗi lần nhận GPS; nhân viên/quản trị xem và duyệt/từ chối ở đây — không tự động áp dụng."""

from fastapi import APIRouter, Depends

from ..core.db import ExtDB
from ..services import reopt as reopt_service
from .deps import STAFF, db_dep, guard, require

router = APIRouter()


@router.get("/routes/{route_id}/reopt-suggestions", summary="Danh sách đề xuất tính lại thứ tự của một tuyến")
def list_suggestions(route_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return reopt_service.list_suggestions(db, route_id)


@router.post("/routes/{route_id}/reopt-suggestions/{suggestion_id}/approve",
            summary="Duyệt đề xuất: áp dụng thứ tự mới vào tuyến")
def approve_suggestion(route_id: int, suggestion_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(reopt_service.decide_suggestion, db, user["user_id"], route_id, suggestion_id, True)


@router.post("/routes/{route_id}/reopt-suggestions/{suggestion_id}/reject",
            summary="Từ chối đề xuất: giữ nguyên thứ tự hiện tại")
def reject_suggestion(route_id: int, suggestion_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(reopt_service.decide_suggestion, db, user["user_id"], route_id, suggestion_id, False)
