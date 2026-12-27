"""Kiểu dữ liệu khu vực cấm/giới hạn theo loại xe ("chọn tuyến theo biển báo")."""

from typing import List, Optional

from pydantic import BaseModel, Field


class ZoneCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    vehicle_types: List[str] = Field(..., min_length=1)
    center_lat: float = Field(..., ge=-90, le=90, allow_inf_nan=False)
    center_lng: float = Field(..., ge=-180, le=180, allow_inf_nan=False)
    radius_m: float = Field(..., gt=0, allow_inf_nan=False)
    note: Optional[str] = Field(None, max_length=255)


class ZoneUpdateIn(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    vehicle_types: Optional[List[str]] = Field(None, min_length=1)
    center_lat: Optional[float] = Field(None, ge=-90, le=90, allow_inf_nan=False)
    center_lng: Optional[float] = Field(None, ge=-180, le=180, allow_inf_nan=False)
    radius_m: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    note: Optional[str] = Field(None, max_length=255)
