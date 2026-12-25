import threading
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from logistics.features.tracking import eta_gateway as eta_gateway
from logistics.core import config
from logistics.core.db import ExtDB
from logistics.core.ratelimit import place_limiter
from logistics.core.schemas import Coord
from logistics.features.orders.schemas import AddressCheckIn, OrderIn, OrderUpdateIn, ReasonIn, RouteOptionsIn
from logistics.features.delivery_routes.schemas import AcceptingIn
from logistics.features.dispatch import instant_service
from logistics.features.places import address_check, geo_quality, place_search
from logistics.core import idempotency
from logistics.features.orders import orders_service as orders
from logistics.core.deps import STAFF, current_user, db_dep, guard, require

router = APIRouter()

_SCOPE_CREATE_ORDER = "create_order"
_CREATE_LOCK = threading.Lock()


@router.post("/orders", status_code=201, summary="Khách hàng tạo đơn")
def create_order(body: OrderIn, user=Depends(require("customer")), db: ExtDB = Depends(db_dep),
                 idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
    with _CREATE_LOCK:
        if idempotency_key:
            existing_id = idempotency.get_existing(db, _SCOPE_CREATE_ORDER, idempotency_key, user["user_id"])
            if existing_id is not None:
                return guard(orders.get_order, db, existing_id, user)
        result = guard(orders.create_order, db, user["user_id"], **body.model_dump())
        if idempotency_key:
            idempotency.remember(db, _SCOPE_CREATE_ORDER, idempotency_key, user["user_id"], result["order_id"])
    if result["pickup_lat"] is not None and config.AUTO_DISPATCH:
        instant_service.dispatch_quietly(db, result["order_id"])
        result = guard(orders.get_order, db, result["order_id"], user)
    return result


@router.post("/route-options", summary="Các đường khác nhau từ điểm lấy tới điểm giao để khách chọn")
def route_options(body: RouteOptionsIn, user=Depends(current_user)):
    place_limiter.check(f"options:{user['user_id']}")
    options = eta_gateway.route_options(body.origin.model_dump(), body.destination.model_dump(), datetime.now(timezone.utc))
    return {"options": options, "note": None if options else "Chưa tính được các đường lúc này. Bạn vẫn đặt được, shipper sẽ đi đường nhanh nhất."}


@router.post("/shippers/me/location", summary="Shipper đang rảnh báo vị trí để nhận đơn ở gần")
def report_place(body: Coord, user=Depends(require("shipper")), db: ExtDB = Depends(db_dep)):
    return guard(instant_service.report_place, db, user["user_id"], body.lat, body.lng)


@router.post("/shippers/me/accepting", summary="Shipper tạm nghỉ hoặc nhận đơn lại; người nghỉ không được tự gán đơn")
def set_accepting(body: AcceptingIn, user=Depends(require("shipper")), db: ExtDB = Depends(db_dep)):
    return guard(instant_service.set_accepting, db, user["user_id"], body.accepting)


@router.post("/orders/{order_id}/dispatch", summary="Nhân viên cho hệ thống tìm shipper ngay cho đơn có điểm lấy hàng")
def dispatch_order(order_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    guard(orders.get_order, db, order_id)
    guard(instant_service.dispatch, db, order_id, by_hand=True)
    return guard(orders.get_order, db, order_id, user)


@router.get("/places/suggest", summary="Gợi ý địa điểm khi gõ")
def suggest_places(q: str = Query(..., min_length=2, max_length=200), user=Depends(current_user)):
    place_limiter.check(f"places:{user['user_id']}")
    return place_search.suggest(q)


@router.get("/places/at", summary="Phường của một điểm vừa chọn trên bản đồ, và có giao tới đó được không")
def describe_place(lat: float = Query(..., ge=-90, le=90), lng: float = Query(..., ge=-180, le=180), user=Depends(current_user)):
    place = geo_quality.check_delivery_point(lat, lng)
    return {"ok": place.ok, "commune": place.commune, "message": place.message}


@router.post("/address-check", summary="So phường/quận trong địa chỉ với từng vị trí (cảnh báo trước khi gửi đơn)")
def check_address(body: AddressCheckIn, user=Depends(current_user)):
    return [address_check.check(body.address, p.lat, p.lng) for p in body.points]


@router.get("/orders", summary="Danh sách đơn theo vai trò")
def list_orders(status: Optional[str] = Query(None, pattern="^(NEW|CONFIRMED|ASSIGNED|IN_DELIVERY|DELIVERED|FAILED|CANCELLED)$"),
                user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return orders.list_orders(db, user, status)


@router.get("/orders/{order_id}", summary="Chi tiết đơn và lịch sử trạng thái")
def get_order(order_id: int, user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    order = guard(orders.get_order, db, order_id, user)
    if not orders.can_view_order(user, order, db):
        raise HTTPException(403, "Không có quyền xem đơn này")
    return order


@router.put("/orders/{order_id}", summary="Sửa đơn (khách: khi Mới tạo; nhân viên: trước khi phân công)")
def update_order(order_id: int, body: OrderUpdateIn, user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return guard(orders.update_order, db, user, order_id, **body.model_dump())


@router.post("/orders/{order_id}/confirm", summary="Nhân viên xác nhận đơn")
def confirm_order(order_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(orders.confirm_order, db, user["user_id"], order_id)


@router.post("/orders/{order_id}/cancel", summary="Hủy đơn")
def cancel_order(order_id: int, body: ReasonIn = ReasonIn(), user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return guard(orders.cancel_order, db, user, order_id, body.reason)


@router.post("/orders/{order_id}/redeliver", summary="Nhân viên cho giao lại đơn giao thất bại (FAILED -> CONFIRMED)")
def redeliver_order(order_id: int, body: ReasonIn = ReasonIn(), user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(orders.redeliver_order, db, user["user_id"], order_id, body.reason)
