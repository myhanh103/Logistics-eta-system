"""Kiểu dữ liệu tuyến, GPS và giao thất bại."""

from typing import List, Optional

from pydantic import BaseModel, Field

from .common import Coord


class FailIn(BaseModel):
    reason: str = Field(..., min_length=1, max_length=255)


class AddOrderIn(BaseModel):
    order_id: int


class RouteIn(BaseModel):
    shipper_id: int
    order_ids: List[int] = Field(..., min_length=1)
    depot: Coord
    optimize: bool = True


class MultiVehicleRouteIn(BaseModel):
    """VRP đa xe (P3): phân nhiều đơn cho nhiều shipper rảnh cùng lúc (sweep quanh kho)."""
    order_ids: List[int] = Field(..., min_length=1)
    depot: Coord
    shipper_ids: Optional[List[int]] = Field(None, description="Bỏ trống = dùng mọi shipper đang AVAILABLE")


class GpsIn(BaseModel):
    lat: float = Field(..., ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(..., ge=-180, le=180, allow_inf_nan=False)
    speed_kmh: Optional[float] = Field(None, ge=0, le=200, allow_inf_nan=False)
    timestamp: Optional[str] = Field(None, description="ISO 8601; bỏ trống = giờ máy chủ")
