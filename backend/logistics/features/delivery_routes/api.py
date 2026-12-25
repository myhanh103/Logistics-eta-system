from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Response

from logistics.core.db import ExtDB
from logistics.core.ratelimit import gps_limiter
from logistics.features.delivery_routes.schemas import (
    AddOrderIn, CancelRouteIn, DeclineIn, DeliverIn, FailIn, GpsIn, MultiVehicleRouteIn, RouteIn,
)
from logistics.features.dispatch import instant_service as instant
from logistics.features.dispatch import rescue_service as rescue
from logistics.features.delivery_routes import routes_service as routes
from logistics.features.dispatch import vrp_service as vrp
from logistics.core import idempotency
from logistics.features.tracking.replay import route_replay
from logistics.features.tracking import service as tracking
from logistics.core.deps import STAFF, db_dep, guard, require

router = APIRouter()


@router.post("/routes", status_code=201, summary="Nhân viên phân công shipper và tạo tuyến nhiều điểm")
def create_route(body: RouteIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(routes.create_route, db, user["user_id"], shipper_id=body.shipper_id, order_ids=body.order_ids,
                  depot=body.depot.model_dump(), optimize=body.optimize)


@router.post("/routes/multi-vehicle", summary="VRP đa xe: nhân viên phân nhiều đơn cho nhiều shipper rảnh cùng lúc")
def create_multi_vehicle_routes(body: MultiVehicleRouteIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vrp.plan_multi_vehicle_routes, db, user["user_id"], order_ids=body.order_ids,
                depot=body.depot and body.depot.model_dump(), shipper_ids=body.shipper_ids, depot_id=body.depot_id)


@router.post("/dispatch-decisions", status_code=201,
             summary="Đề xuất chia đơn cho shipper kèm lý do (chưa tạo tuyến, chờ người duyệt)")
def propose_dispatch(body: MultiVehicleRouteIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vrp.propose, db, user["user_id"], order_ids=body.order_ids, depot=body.depot and body.depot.model_dump(),
                 shipper_ids=body.shipper_ids, depot_id=body.depot_id)


@router.post("/routes/{route_id}/rescue", status_code=201, summary="Xe hỏng: đề xuất ai tới lấy hàng và giao tiếp (chờ duyệt)")
def propose_rescue(route_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(rescue.propose, db, user["user_id"], route_id)


@router.get("/dispatch-decisions", summary="Các đề xuất chia đơn gần đây, dự kiến so với thực tế")
def list_dispatch(limit: int = 20, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return vrp.list_decisions(db, limit)


@router.post("/dispatch-decisions/{decision_id}/approve", summary="Duyệt đề xuất: tạo tuyến")
def approve_dispatch(decision_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    kind = guard(vrp.get_decision, db, decision_id)["kind"]
    return guard((rescue if kind == "RESCUE" else vrp).approve, db, user["user_id"], decision_id)


@router.post("/dispatch-decisions/{decision_id}/reject", summary="Bỏ đề xuất")
def reject_dispatch(decision_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vrp.reject, db, user["user_id"], decision_id)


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


@router.get("/routes/{route_id}/replay", summary="Xem lại chuyến đã chạy: vết GPS, ETA, điểm giao và cảnh báo theo thời gian")
def get_replay(route_id: int, user=Depends(require(*STAFF, "shipper")), db: ExtDB = Depends(db_dep)):
    route = guard(routes.get_route, db, route_id, False)
    if user["role"] == "shipper" and route["shipper_user_id"] != user["user_id"]:
        raise HTTPException(403, "Tuyến này không thuộc về bạn")
    return route_replay(db, route_id)


@router.get("/routes/{route_id}/gpx", summary="Tải vết GPS của tuyến (GPX) để làm dữ liệu đo thật")
def get_gpx(route_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return Response(guard(tracking.route_gpx, db, route_id), media_type="application/gpx+xml",
                    headers={"Content-Disposition": f'attachment; filename="route-{route_id}.gpx"'})


@router.post("/routes/{route_id}/start", summary="Shipper bắt đầu giao")
def start_route(route_id: int, user=Depends(require("shipper")), db: ExtDB = Depends(db_dep)):
    return guard(routes.start_route, db, user, route_id)


@router.post("/routes/{route_id}/gps", summary="Shipper gửi vị trí GPS: ghi nhận, tính lại ETA, cảnh báo trễ")
def post_gps(route_id: int, body: GpsIn, user=Depends(require("shipper")), db: ExtDB = Depends(db_dep),
            idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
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
    return guard(routes.fail_stop, db, user, route_id, order_id, body.reason, body.reason_code)


@router.post("/routes/{route_id}/orders/{order_id}/decline",
             summary="Shipper từ chối đơn tự gán khi chưa lấy hàng: hệ thống tìm người khác")
def decline_order(route_id: int, order_id: int, body: DeclineIn = DeclineIn(), user=Depends(require("shipper")),
                  db: ExtDB = Depends(db_dep)):
    return guard(instant.decline, db, user, route_id, order_id, body.reason)


@router.post("/routes/{route_id}/orders/{order_id}/deliver",
             summary="Shipper xác nhận đã giao (GPS tới điểm chỉ là 'đã tới', chưa phải 'đã giao')")
def deliver_order(route_id: int, order_id: int, body: DeliverIn = DeliverIn(), user=Depends(require("shipper")),
                  db: ExtDB = Depends(db_dep)):
    return guard(routes.deliver_stop, db, user, route_id, order_id, body.code, body.no_code_reason)


@router.post("/routes/{route_id}/pickups/{pickup_id}/confirm", summary="Shipper đã lấy hàng từ xe hỏng")
def confirm_pickup(route_id: int, pickup_id: int, user=Depends(require("shipper")), db: ExtDB = Depends(db_dep)):
    return guard(routes.confirm_pickup, db, user, route_id, pickup_id)


@router.post("/routes/{route_id}/cancel",
             summary="Nhân viên hủy tuyến (xe hỏng, shipper nghỉ): đơn chưa giao về 'Đã xác nhận' để gán lại")
def cancel_route(route_id: int, body: CancelRouteIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(routes.cancel_route, db, user, route_id, body.reason)


@router.post("/routes/{route_id}/orders", status_code=201,
            summary="Nhân viên thêm đơn mới vào tuyến đang chạy/chờ chạy (trigger đánh giá tính lại tuyến)")
def add_order(route_id: int, body: AddOrderIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(routes.add_order_to_route, db, user, route_id, body.order_id)
