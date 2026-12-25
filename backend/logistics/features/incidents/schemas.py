from typing import Optional

from pydantic import BaseModel, Field


class ExceptionIn(BaseModel):
    category: str = Field(..., min_length=1, max_length=40)
    order_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=500)
