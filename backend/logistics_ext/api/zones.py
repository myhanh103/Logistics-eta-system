"""Khu vực cấm/giới hạn theo loại xe ("chọn tuyến theo biển báo", xem services/zones.py) —
chỉ nhân viên/quản trị quản lý."""

from fastapi import APIRouter, Depends

from ..core.db import ExtDB
from ..schemas.zones import ZoneCreateIn, ZoneUpdateIn
from ..services import zones as zones_service
from .deps import STAFF, db_dep, guard, require

router = APIRouter()


@router.post("/restricted-zones", status_code=201, summary="Thêm khu vực cấm/giới hạn theo loại xe")
def create_zone(body: ZoneCreateIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(zones_service.create_zone, db, **body.model_dump())


@router.get("/restricted-zones", summary="Danh sách khu vực cấm/giới hạn")
def list_zones(user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return zones_service.list_zones(db)


@router.get("/restricted-zones/{zone_id}", summary="Chi tiết một khu vực")
def get_zone(zone_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(zones_service.get_zone, db, zone_id)


@router.put("/restricted-zones/{zone_id}", summary="Sửa khu vực")
def update_zone(zone_id: int, body: ZoneUpdateIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(zones_service.update_zone, db, zone_id, **body.model_dump())


@router.delete("/restricted-zones/{zone_id}", status_code=204, summary="Xoá khu vực")
def delete_zone(zone_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    guard(zones_service.delete_zone, db, zone_id)
