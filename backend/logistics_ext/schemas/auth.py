"""Kiểu dữ liệu tài khoản và khách hàng."""

from typing import Optional

from pydantic import BaseModel, Field


class RegisterIn(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=1, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    address: Optional[str] = Field(None, max_length=255)
    lat: Optional[float] = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: Optional[float] = Field(None, ge=-180, le=180, allow_inf_nan=False)
    # Khách tự chọn "customer" (mặc định, kích hoạt ngay) hoặc "shipper" (tạo xong
    # phải chờ nhân viên duyệt mới đăng nhập được). Cố ý KHÔNG dùng Field(pattern=...)
    # để validate: giá trị khác "shipper" (vd. "admin", "staff", rác, hoặc để trống)
    # đều lặng lẽ rơi về "customer" ở route xử lý bên dưới — không tự đăng ký làm
    # admin/staff được dù gửi gì trong body (giữ đúng hành vi bảo mật cũ).
    role: Optional[str] = None
    vehicle_id: Optional[str] = Field(None, max_length=64)


class LoginIn(BaseModel):
    username: str
    password: str


class StaffUserIn(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(..., pattern="^(admin|staff|manager|shipper)$")
    full_name: str = Field(..., min_length=1, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    vehicle_id: Optional[str] = Field(None, max_length=64)


class ShipperUpdateIn(BaseModel):
    full_name: Optional[str] = Field(None, min_length=1, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    vehicle_id: Optional[str] = Field(None, max_length=64)


class CustomerUpdateIn(BaseModel):
    full_name: Optional[str] = Field(None, min_length=1, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)
    address: Optional[str] = Field(None, max_length=255)
    lat: Optional[float] = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: Optional[float] = Field(None, ge=-180, le=180, allow_inf_nan=False)
