from typing import List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from logistics.core.schemas import Coord


class FailIn(BaseModel):
    reason_code: Optional[Literal["CUSTOMER_UNAVAILABLE", "WRONG_ADDRESS", "REFUSED", "DAMAGED", "OTHER"]] = None
    reason: Optional[str] = Field(None, max_length=255)

    @model_validator(mode="after")
    def _need_reason(self):
        self.reason = (self.reason or "").strip() or None
        if not self.reason and (self.reason_code is None or self.reason_code == "OTHER"):
            raise ValueError("Cần chọn lý do chuẩn hoặc nhập ghi chú (lý do 'Lý do khác' bắt buộc có ghi chú)")
        return self


class DeliverIn(BaseModel):
    code: Optional[str] = Field(None, max_length=8, description="Mã nhận hàng 4 số khách đọc")
    no_code_reason: Optional[str] = Field(None, max_length=255, description="Lý do giao khi không có mã")


class AcceptingIn(BaseModel):
    accepting: bool


class DeclineIn(BaseModel):
    reason: str = Field("", max_length=255)


class CancelRouteIn(BaseModel):
    reason: str = Field(..., min_length=1, max_length=255)


class AddOrderIn(BaseModel):
    order_id: int


class RouteIn(BaseModel):
    shipper_id: int
    order_ids: List[int] = Field(..., min_length=1)
    depot: Coord
    optimize: bool = True


class MultiVehicleRouteIn(BaseModel):
    order_ids: List[int] = Field(..., min_length=1)
    depot: Optional[Coord] = Field(None, description="Bỏ trống = dùng các kho đã khai, mỗi đơn lấy ở kho gần nhất")
    depot_id: Optional[int] = Field(None, description="Chỉ dùng một kho đã khai")
    shipper_ids: Optional[List[int]] = Field(None, description="Bỏ trống = dùng mọi shipper đang AVAILABLE")


class GpsIn(BaseModel):
    lat: float = Field(..., ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(..., ge=-180, le=180, allow_inf_nan=False)
    speed_kmh: Optional[float] = Field(None, ge=0, le=200, allow_inf_nan=False)
    timestamp: Optional[str] = Field(None, description="ISO 8601; bỏ trống = giờ máy chủ")
    accuracy_m: Optional[float] = Field(None, ge=0, le=100_000, allow_inf_nan=False, description="Sai số thiết bị báo (m)")
