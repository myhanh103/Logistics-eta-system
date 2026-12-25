from typing import Annotated, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field, StringConstraints

from logistics.core.schemas import Coord, Phone


class ItemIn(BaseModel):
    item_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    quantity: int = Field(1, ge=1, le=10000)
    weight_kg: float = Field(0.0, ge=0, le=100000, allow_inf_nan=False, description="Cân nặng MỘT món (kg); tổng = x quantity")


_Lng = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
_Lat = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]


class LineIn(BaseModel):
    type: Literal["LineString"]
    coordinates: List[Tuple[_Lng, _Lat]] = Field(..., min_length=2, max_length=5000)


class RouteChoiceIn(BaseModel):
    distance_km: float = Field(..., ge=0, le=1000, allow_inf_nan=False)
    duration_min: float = Field(..., ge=0, le=6000, allow_inf_nan=False)
    geometry: LineIn


class RouteOptionsIn(BaseModel):
    origin: Coord
    destination: Coord


class OrderIn(BaseModel):
    items: List[ItemIn] = Field(..., min_length=1, max_length=50)
    delivery_address: Optional[str] = Field(None, max_length=255)
    lat: Optional[float] = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: Optional[float] = Field(None, ge=-180, le=180, allow_inf_nan=False)
    deadline: Optional[str] = Field(None, description="ISO 8601, ở tương lai")
    ready_at: Optional[str] = Field(None, description="ISO 8601: khách chỉ nhận từ giờ này; bỏ trống = lúc nào cũng được")
    service_s: float = Field(120.0, ge=0, le=7200, allow_inf_nan=False)
    note: Optional[str] = Field(None, max_length=500)
    pickup_address: Optional[str] = Field(None, max_length=255, description="Điểm lấy hàng; có thì hệ thống tự tìm shipper ngay")
    pickup_lat: Optional[float] = Field(None, ge=-90, le=90, allow_inf_nan=False)
    pickup_lng: Optional[float] = Field(None, ge=-180, le=180, allow_inf_nan=False)
    route_choice: Optional[RouteChoiceIn] = Field(None, description="Đường khách chọn trong /route-options")
    recipient_name: Optional[str] = Field(None, max_length=100, description="Người nhận, khi khác người đặt")
    recipient_phone: Optional[Phone] = None


class OrderUpdateIn(BaseModel):
    delivery_address: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]] = None
    lat: Optional[float] = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: Optional[float] = Field(None, ge=-180, le=180, allow_inf_nan=False)
    deadline: Optional[str] = None
    ready_at: Optional[str] = None
    note: Optional[str] = Field(None, max_length=500)


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=255)


class AddressCheckIn(BaseModel):
    address: str = Field(..., max_length=255)
    points: List[Coord] = Field(..., min_length=1, max_length=10)
