"""Fleet management: CRUD xe và gán/gỡ xe cho shipper (chỉ nhân viên/quản trị)."""

from typing import Optional

from fastapi import APIRouter, Depends

from ..core.db import ExtDB
from ..schemas.vehicles import VehicleAssignIn, VehicleCreateIn, VehicleUpdateIn
from ..services import vehicles as vehicles_service
from .deps import STAFF, db_dep, guard, require

router = APIRouter()


@router.post("/vehicles", status_code=201, summary="Thêm xe mới vào đội xe")
def create_vehicle(body: VehicleCreateIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vehicles_service.create_vehicle, db, **body.model_dump())


@router.get("/vehicles", summary="Danh sách xe, có thể lọc theo trạng thái")
def list_vehicles(status: Optional[str] = None, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return vehicles_service.list_vehicles(db, status)


@router.get("/vehicles/{vehicle_id}", summary="Chi tiết một xe")
def get_vehicle(vehicle_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vehicles_service.get_vehicle, db, vehicle_id)


@router.put("/vehicles/{vehicle_id}", summary="Sửa thông tin xe")
def update_vehicle(vehicle_id: int, body: VehicleUpdateIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vehicles_service.update_vehicle, db, vehicle_id, **body.model_dump())


@router.delete("/vehicles/{vehicle_id}", status_code=204, summary="Xoá xe (phải gỡ gán shipper trước)")
def delete_vehicle(vehicle_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    guard(vehicles_service.delete_vehicle, db, vehicle_id)


@router.post("/vehicles/{vehicle_id}/assign", summary="Gán xe cho một shipper")
def assign_vehicle(vehicle_id: int, body: VehicleAssignIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vehicles_service.assign_vehicle, db, vehicle_id, body.shipper_id)


@router.post("/vehicles/{vehicle_id}/unassign", summary="Gỡ gán xe khỏi shipper hiện tại")
def unassign_vehicle(vehicle_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(vehicles_service.unassign_vehicle, db, vehicle_id)
