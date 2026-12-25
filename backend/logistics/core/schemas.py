import re
from typing import Annotated, Optional

from pydantic import AfterValidator, BaseModel, Field, StringConstraints


def _phone(value: str) -> Optional[str]:
    if value and (not re.fullmatch(r"\+?[\d .()-]+", value) or not 8 <= len(re.sub(r"\D", "", value)) <= 15):
        raise ValueError("Số điện thoại cần 8 đến 15 chữ số")
    return value or None


Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=20), AfterValidator(_phone)]
PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Coord(BaseModel):
    lat: float = Field(..., ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(..., ge=-180, le=180, allow_inf_nan=False)
