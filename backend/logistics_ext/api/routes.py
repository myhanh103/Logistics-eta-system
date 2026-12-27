"""Tuyến nhiều điểm, GPS và giao thất bại."""

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException

from ..core.db import ExtDB
from ..core.ratelimit import gps_limiter
from ..schemas.routes import AddOrderIn, FailIn, GpsIn, MultiVehicleRouteIn, RouteIn
from ..services import idempotency, routes, tracking, vrp
from .deps import STAFF, db_dep, guard, require

router = APIRouter()


@router.post("/routes", status_code=201, summary="Nhân viên phân công shipper và tạo tuyến nhiều điểm")
def create_route(body: RouteIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(routes.create_route, db, user["user_id"], shipper_id=body.shipper_id, order_ids=body.order_ids,
                  depot=body.depot.model_dump(), optimize=body.optimize)


@router.post("/routes/multi-vehicle", summary="VRP đa xe: nhân viên phân nhiều đơn cho nhiều shipper rảnh cùng lúc")
def create_multi_vehicle_routes(body: MultiVehicleRouteIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vrp.plan_multi_vehicle_routes, db, user["user_id"], order_ids=body.order_ids,
                depot=body.depot.model_dump(), shipper_ids=body.shipper_ids)


@router.get("/routes", summary="Danh sách tuyến (shipper chỉ thấy tuyến của mình)")
def list_routes(user=Depends(require(*STAFF, "shipper")), db: ExtDB = Depends(db_dep)):
    return routes.list_routes(db, user)


@router.get("/routes/{route_id}", summary="Chi tiết tuyến kèm ETA hiện tại")
def get_route(route_id: int, user=Depends(require(*STAFF, "shipper")), db: ExtDB = Depends(db_dep)):
    route = guard(routes.get_route, db, route_id)
    if user["role"] == "shipper" and route["shipper_user_id"] != user["user_id"]:
        raise HTTPException(403, "Tuyến này không thuộc về bạn")
    return route


@router.get("/routes/{route_id}/eta-history", summary="Lịch sử ETA đã ghi nhận của một tuyến")
def get_eta_history(route_id: int, user=Depends(require(*STAFF, "shipper")), db: ExtDB = Depends(db_dep)):
    route = guard(routes.get_route, db, route_id, False)
    if user["role"] == "shipper" and route["shipper_user_id"] != user["user_id"]:
        raise HTTPException(403, "Tuyến này không thuộc về bạn")
    return guard(routes.eta_history, db, route_id)


@router.post("/routes/{route_id}/start", summary="Shipper bắt đầu giao")
def start_route(route_id: int, user=Depends(require("shipper")), db: ExtDB = Depends(db_dep)):
    return guard(routes.start_route, db, user, route_id)


@router.post("/routes/{route_id}/gps", summary="Shipper gửi vị trí GPS: ghi nhận, tính lại ETA, cảnh báo trễ")
def post_gps(route_id: int, body: GpsIn, user=Depends(require("shipper")), db: ExtDB = Depends(db_dep),
            idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
    """Giới hạn số lần gửi/phút cho mỗi shipper (chống gửi dồn dập). Gửi kèm header Idempotency-Key
    để an toàn khi gửi lại cùng một điểm GPS (mất mạng, app tự thử lại): lần gửi lại không ghi
    nhận thêm lần nữa, chỉ báo là đã xử lý."""
    scope = f"gps:{route_id}"
    if idempotency_key and idempotency.get_existing(db, scope, idempotency_key, user["user_id"]) is not None:
        return {"duplicate": True, "message": "Yêu cầu này đã được xử lý trước đó (Idempotency-Key trùng)."}
    gps_limiter.check(f"gps:{user['user_id']}")
    result = guard(tracking.record_gps, db, user, route_id, **body.model_dump())
    if idempotency_key:
        idempotency.remember(db, scope, idempotency_key, user["user_id"], route_id)
    return result


@router.post("/routes/{route_id}/orders/{order_id}/fail", summary="Shipper báo giao thất bại")
def fail_order(route_id: int, order_id: int, body: FailIn, user=Depends(require("shipper")), db: ExtDB = Depends(db_dep)):
    return guard(routes.fail_stop, db, user, route_id, order_id, body.reason)


@router.post("/routes/{route_id}/orders", status_code=201,
            summary="Nhân viên thêm đơn mới vào tuyến đang chạy/chờ chạy (trigger đánh giá tính lại tuyến)")
def add_order(route_id: int, body: AddOrderIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(routes.add_order_to_route, db, user, route_id, body.order_id)
