"""Cảnh báo, giám sát tiến độ và thông báo."""

from fastapi import APIRouter, Depends

from ..core.db import ExtDB
from ..services import alerts as alerts_service
from ..services import notifications as notifications_service
from ..services import routes as routes_service
from .deps import STAFF, current_user, db_dep, guard, require

router = APIRouter()


@router.get("/alerts", summary="Nhân viên xem cảnh báo giao trễ")
def alerts(only_open: bool = True, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return alerts_service.list_alerts(db, only_open)


@router.get("/monitor", summary="Nhân viên theo dõi tiến độ các tuyến đang chạy")
def monitor(user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return routes_service.monitor(db)


@router.get("/notifications", summary="Thông báo của tôi")
def notifications(unread_only: bool = False, user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return notifications_service.list_notifications(db, user["user_id"], unread_only)


@router.post("/notifications/read-all", summary="Đánh dấu đã đọc tất cả")
def read_all(user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return {"updated": notifications_service.mark_read(db, user["user_id"], None)}


@router.post("/notifications/{notification_id}/read", summary="Đánh dấu đã đọc một thông báo")
def read_one(notification_id: int, user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return {"updated": guard(notifications_service.mark_read, db, user["user_id"], notification_id)}
