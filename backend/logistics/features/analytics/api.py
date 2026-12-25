from typing import Optional

from fastapi import APIRouter, Depends, Query

from logistics.core.db import ExtDB
from logistics.features.analytics import delay_cause_service, eta_accuracy_service, kpi_service
from logistics.features.tracking import alerts_service
from logistics.features.delivery_routes import routes_service
from logistics.features.notifications import notifications as notifications_service
from logistics.core.deps import STAFF, current_user, db_dep, guard, require

router = APIRouter()


@router.get("/alerts", summary="Nhân viên xem cảnh báo giao trễ")
def alerts(only_open: bool = True, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return alerts_service.list_alerts(db, only_open)


@router.get("/monitor", summary="Nhân viên theo dõi tiến độ các tuyến đang chạy")
def monitor(user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return routes_service.monitor(db)


@router.get("/reports/eta-accuracy", summary="Báo cáo độ chính xác ETA (so giờ tới thật) và cảnh báo (so hạn giao) — nhân viên")
def eta_accuracy(route_id: Optional[int] = None, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return eta_accuracy_service.eta_accuracy(db, route_id)


@router.get("/reports/kpi", summary="Chỉ số vận hành N ngày gần đây: đúng hạn, thất bại, sai số ETA, chất lượng dữ liệu")
def kpi(days: int = Query(7, ge=1, le=90), user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return kpi_service.kpi(db, days)


@router.get("/reports/delay-causes", summary="Vì sao đơn giao trễ: số phút theo từng nguyên nhân")
def delay_causes(days: int = Query(7, ge=1, le=90), user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return delay_cause_service.delay_causes(db, days)


@router.get("/notifications", summary="Thông báo của tôi")
def notifications(unread_only: bool = False, user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return notifications_service.list_notifications(db, user["user_id"], unread_only)


@router.post("/notifications/read-all", summary="Đánh dấu đã đọc tất cả")
def read_all(user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return {"updated": notifications_service.mark_read(db, user["user_id"], None)}


@router.post("/notifications/{notification_id}/read", summary="Đánh dấu đã đọc một thông báo")
def read_one(notification_id: int, user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return {"updated": guard(notifications_service.mark_read, db, user["user_id"], notification_id)}
