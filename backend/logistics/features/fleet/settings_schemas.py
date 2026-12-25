from pydantic import BaseModel, Field

from logistics.core.schemas import Coord


class DepotIn(Coord):
    name: str = Field(..., min_length=1, max_length=80)


class CostRateIn(BaseModel):
    vehicle_type: str = Field(..., pattern="^(MOTORBIKE|VAN|TRUCK)$")
    per_km: float = Field(..., ge=0, le=10_000_000, allow_inf_nan=False)
    per_hour: float = Field(..., ge=0, le=10_000_000, allow_inf_nan=False)
