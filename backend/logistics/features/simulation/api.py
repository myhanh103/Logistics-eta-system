from typing import Optional

from fastapi import APIRouter, Depends, Query

from logistics.core.db import ExtDB
from logistics.features.simulation.schemas import ApplySimulateIn, SimulateIn
from logistics.features.simulation import simulation_service, trip_run_service
from logistics.core.deps import STAFF, db_dep, guard, require

router = APIRouter()


@router.post("/routes/{route_id}/simulate", summary="Mô phỏng what-if cho một tuyến (không ghi gì vào dữ liệu thật)")
def simulate(route_id: int, body: SimulateIn, user=Depends(require(*STAFF, "shipper")), db: ExtDB = Depends(db_dep)):
    return guard(simulation_service.simulate, db, user, route_id, scenario=body.scenario,
                vehicle_delay_min=body.vehicle_delay_min, remove_order_id=body.remove_order_id,
                add_order=body.add_order.model_dump() if body.add_order else None)


@router.post("/routes/{route_id}/simulate/apply",
            summary="Áp dụng thật kết quả mô phỏng (remove_order/add_order) — chỉ nhân viên/quản trị")
def apply_simulate(route_id: int, body: ApplySimulateIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(simulation_service.apply_simulation, db, user, route_id, scenario=body.scenario,
                remove_order_id=body.remove_order_id, add_order_id=body.add_order_id)


@router.get("/trips/{trip_id}/simulate-run",
            summary="Mô phỏng xe chạy hết chuyến kèm dự báo từng chặng, có thể thêm một đoạn kẹt xe (không ghi gì)")
def simulate_run(trip_id: str, jam_at: Optional[float] = Query(None, ge=0, le=1, description="Kẹt xe bắt đầu ở phần nào của quãng đường (0..1)"),
                 start_at: Optional[str] = Query(None, description="Giờ xuất phát giả định, ISO 8601; bỏ trống = bây giờ"),
                 user=Depends(require(*STAFF, "shipper")), db: ExtDB = Depends(db_dep)):
    return guard(trip_run_service.simulate_run, db, user, trip_id, jam_at=jam_at, start_at=start_at)


@router.get("/simulation/routes", summary="Các tuyến trong hệ thống có thể chọn để chạy mô phỏng")
def simulation_routes(user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return trip_run_service.routes_to_simulate(db)
