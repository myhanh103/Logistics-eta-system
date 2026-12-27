"""Kiểu dữ liệu quản lý xe (Fleet management)."""

from typing import Optional

from pydantic import BaseModel, Field


class VehicleCreateIn(BaseModel):
    plate_number: str = Field(..., min_length=1, max_length=20)
    vehicle_type: str = Field(..., pattern="^(MOTORBIKE|VAN|TRUCK)$")
    capacity_kg: Optional[float] = Field(None, ge=0)
    note: Optional[str] = Field(None, max_length=255)


class VehicleUpdateIn(BaseModel):
    plate_number: Optional[str] = Field(None, min_length=1, max_length=20)
    vehicle_type: Optional[str] = Field(None, pattern="^(MOTORBIKE|VAN|TRUCK)$")
    capacity_kg: Optional[float] = Field(None, ge=0)
    status: Optional[str] = Field(None, pattern="^(ACTIVE|MAINTENANCE|INACTIVE)$")
    note: Optional[str] = Field(None, max_length=255)


class VehicleAssignIn(BaseModel):
    shipper_id: int
