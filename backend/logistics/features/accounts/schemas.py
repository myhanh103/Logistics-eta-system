from typing import Optional

from pydantic import BaseModel, Field

from logistics.core.schemas import PersonName, Phone


class RegisterIn(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: PersonName
    phone: Optional[Phone] = None
    address: Optional[str] = Field(None, max_length=255)
    lat: Optional[float] = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: Optional[float] = Field(None, ge=-180, le=180, allow_inf_nan=False)
    role: Optional[str] = None
    vehicle_id: Optional[str] = Field(None, max_length=64)


class LoginIn(BaseModel):
    username: str
    password: str


class PasswordChangeIn(BaseModel):
    current_password: str = Field(..., max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class ProfileIn(BaseModel):
    full_name: PersonName
    phone: Optional[Phone] = Field(None, description="Không gửi: giữ nguyên; chuỗi rỗng: xoá")


class StaffUserIn(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(..., pattern="^(admin|manager|shipper)$")
    full_name: PersonName
    phone: Optional[Phone] = None
    vehicle_id: Optional[str] = Field(None, max_length=64)


class ShipperUpdateIn(BaseModel):
    full_name: Optional[PersonName] = None
    phone: Optional[Phone] = None
    vehicle_id: Optional[str] = Field(None, max_length=64)
    shift_hours: Optional[float] = Field(None, gt=0, le=24, allow_inf_nan=False, description="Số giờ chạy tối đa một ngày")


class CustomerUpdateIn(BaseModel):
    full_name: Optional[PersonName] = None
    phone: Optional[Phone] = None
    address: Optional[str] = Field(None, max_length=255)
    lat: Optional[float] = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: Optional[float] = Field(None, ge=-180, le=180, allow_inf_nan=False)
