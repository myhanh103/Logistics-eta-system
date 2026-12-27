"""Kiểu dữ liệu đơn hàng."""

from typing import List, Optional

from pydantic import BaseModel, Field


class ItemIn(BaseModel):
    item_name: str = Field(..., min_length=1, max_length=120)
    quantity: int = Field(1, ge=1, le=10000)
    weight_kg: float = Field(0.0, ge=0, le=100000, allow_inf_nan=False)


class OrderIn(BaseModel):
    items: List[ItemIn] = Field(..., min_length=1, max_length=50)
    delivery_address: Optional[str] = Field(None, max_length=255)
    lat: Optional[float] = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: Optional[float] = Field(None, ge=-180, le=180, allow_inf_nan=False)
    deadline: Optional[str] = Field(None, description="ISO 8601, ở tương lai")
    service_s: float = Field(120.0, ge=0, le=7200, allow_inf_nan=False)
    note: Optional[str] = Field(None, max_length=500)


class OrderUpdateIn(BaseModel):
    delivery_address: Optional[str] = Field(None, max_length=255)
    lat: Optional[float] = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: Optional[float] = Field(None, ge=-180, le=180, allow_inf_nan=False)
    deadline: Optional[str] = None
    note: Optional[str] = Field(None, max_length=500)


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=255)
