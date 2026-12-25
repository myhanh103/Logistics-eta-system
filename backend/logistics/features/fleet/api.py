from typing import Optional

from fastapi import APIRouter, Depends

from logistics.core.db import ExtDB
from logistics.features.fleet.schemas import (
    MyVehicleIn, VehicleAssignIn, VehicleCreateIn, VehicleDepotIn, VehicleUpdateIn,
)
from logistics.features.fleet import vehicles_service
from logistics.core.deps import STAFF, db_dep, guard, require
from logistics.features.dispatch.triggers import guard_then_dispatch

router = APIRouter()


@router.post("/vehicles", status_code=201, summary="Thêm xe mới vào đội xe")
def create_vehicle(body: VehicleCreateIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vehicles_service.create_vehicle, db, **body.model_dump(), actor=user["user_id"])


@router.get("/vehicles", summary="Danh sách xe, có thể lọc theo trạng thái")
def list_vehicles(status: Optional[str] = None, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return vehicles_service.list_vehicles(db, status)


@router.get("/vehicles/{vehicle_id}", summary="Chi tiết một xe")
def get_vehicle(vehicle_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vehicles_service.get_vehicle, db, vehicle_id)


@router.put("/vehicles/{vehicle_id}", summary="Sửa thông tin xe")
def update_vehicle(vehicle_id: int, body: VehicleUpdateIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard_then_dispatch(vehicles_service.update_vehicle, db, vehicle_id, **body.model_dump(), actor=user["user_id"])


@router.delete("/vehicles/{vehicle_id}", status_code=204, summary="Xoá xe (phải gỡ gán shipper trước)")
def delete_vehicle(vehicle_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    guard(vehicles_service.delete_vehicle, db, vehicle_id, actor=user["user_id"])


@router.post("/vehicles/{vehicle_id}/assign", summary="Gán xe cho một shipper")
def assign_vehicle(vehicle_id: int, body: VehicleAssignIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard_then_dispatch(vehicles_service.assign_vehicle, db, vehicle_id, body.shipper_id, actor=user["user_id"])


@router.post("/vehicles/{vehicle_id}/unassign", summary="Gỡ gán xe khỏi shipper hiện tại")
def unassign_vehicle(vehicle_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vehicles_service.unassign_vehicle, db, vehicle_id, actor=user["user_id"])


@router.put("/vehicles/{vehicle_id}/depot", summary="Đặt kho xuất phát của xe (null = kho nào cũng được)")
def set_vehicle_depot(vehicle_id: int, body: VehicleDepotIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vehicles_service.set_vehicle_depot, db, vehicle_id, body.depot_id, actor=user["user_id"])


@router.put("/shippers/me/vehicle", summary="Shipper chưa có xe tự khai xe riêng để nhận đơn")
def declare_own_vehicle(body: MyVehicleIn, user=Depends(require("shipper")), db: ExtDB = Depends(db_dep)):
    return guard_then_dispatch(vehicles_service.declare_own_vehicle, db, user["user_id"], **body.model_dump())
