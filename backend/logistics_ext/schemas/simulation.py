"""Kiểu dữ liệu mô phỏng what-if (xem services/simulation.py)."""

from typing import Optional

from pydantic import BaseModel, Field


class AddOrderSim(BaseModel):
    lat: float = Field(..., ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(..., ge=-180, le=180, allow_inf_nan=False)
    deadline: Optional[str] = Field(None, description="ISO 8601, bỏ trống = không có hạn chót")


class SimulateIn(BaseModel):
    scenario: str = Field(..., description="vehicle_delay | remove_order | add_order")
    vehicle_delay_min: Optional[float] = Field(None, ge=0, le=24 * 60, allow_inf_nan=False)
    remove_order_id: Optional[int] = None
    add_order: Optional[AddOrderSim] = None


class ApplySimulateIn(BaseModel):
    """Khác SimulateIn: add_order ở đây là add_order_id (đơn THẬT đã tồn tại), không phải toạ độ
    giả định — apply cần gán một đơn có thật vào tuyến, xem services/simulation.apply_simulation."""
    scenario: str = Field(..., description="remove_order | add_order (vehicle_delay không áp dụng được)")
    remove_order_id: Optional[int] = None
    add_order_id: Optional[int] = None
