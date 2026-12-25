from fastapi import APIRouter, Depends

from logistics.core.db import ExtDB
from logistics.features.fleet.settings_schemas import CostRateIn, DepotIn
from logistics.features.fleet import settings_service as settings
from logistics.core.deps import STAFF, db_dep, guard, require

router = APIRouter()


@router.get("/depots", summary="Danh sách kho")
def list_depots(user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return settings.list_depots(db)


@router.post("/depots", status_code=201, summary="Thêm kho")
def create_depot(body: DepotIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(settings.create_depot, db, **body.model_dump(), actor=user["user_id"])


@router.delete("/depots/{depot_id}", status_code=204, summary="Xoá kho (tuyến cũ không bị ảnh hưởng)")
def delete_depot(depot_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    guard(settings.delete_depot, db, depot_id, actor=user["user_id"])


@router.get("/cost-rates", summary="Đơn giá theo loại xe (VND)")
def get_cost_rates(user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return settings.cost_rates(db)


@router.put("/cost-rates", summary="Nhập đơn giá một loại xe (VND)")
def set_cost_rate(body: CostRateIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return settings.set_cost_rate(db, **body.model_dump(), actor=user["user_id"])
