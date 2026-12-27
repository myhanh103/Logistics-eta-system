"""Kiểu dữ liệu báo sự cố (quản lý sự cố thống nhất, xem services/exceptions.py).

category không ràng buộc Literal ở đây: services.exceptions.report_exception tự kiểm tra so với
CATEGORIES (422 nếu sai) và bảng exceptions cũng có CHECK — validate 2 lớp là đủ, không cần lặp
danh sách loại sự cố ở tầng schema (dễ lệch nếu sau này thêm loại mới mà quên sửa một trong hai chỗ)."""

from typing import Optional

from pydantic import BaseModel, Field


class ExceptionIn(BaseModel):
    category: str = Field(..., min_length=1, max_length=40)
    order_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=500)
