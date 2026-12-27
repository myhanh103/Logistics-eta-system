from pydantic import BaseModel, Field, field_validator
from typing import Any, Dict, List, Optional

from app.services.multistop_optimizer import MAX_STOPS

class Location(BaseModel):
    lat: float = Field(..., ge=-90.0, le=90.0, allow_inf_nan=False)
    lng: float = Field(..., ge=-180.0, le=180.0, allow_inf_nan=False)

# Class phục vụ cho route_selector.py
class CandidateRoute(BaseModel):
    route_id: str
    distance_km: float
    predicted_duration_min: float
    baseline_duration_min: float
    geometry: Optional[str] = None

# Schemas phục vụ cho 3.5.2 /routes/compare
class RouteCompareRequest(BaseModel):
    origin: Location
    destination: Location
    departure_time: Optional[str] = "2026-10-25T08:30:00Z"

class RouteCompareItem(BaseModel):
    route_id: str
    distance_km: float
    predicted_eta_min: float
    source: str
    status: str

class RouteCompareResponse(BaseModel):
    recommended_route_id: str
    routes: List[RouteCompareItem]
    selection_reason: str

# --- Schemas cho Nhiệm vụ 3.5.3 /routes/multistop ---
class GeoDeliveryPoint(BaseModel):
    order_id: str = Field(..., min_length=1)
    lat: float = Field(..., ge=-90.0, le=90.0, allow_inf_nan=False)
    lng: float = Field(..., ge=-180.0, le=180.0, allow_inf_nan=False)
    service_s: Optional[float] = Field(0.0, ge=0.0, allow_inf_nan=False)
    deadline_s: Optional[float] = Field(None, ge=0.0, allow_inf_nan=False)

    @field_validator("order_id")
    @classmethod
    def _non_empty_order_id(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("order_id không được để trống")
        return stripped

class MultistopRequest(BaseModel):
    depot: Location
    delivery_points: List[GeoDeliveryPoint] = Field(..., min_length=1, max_length=MAX_STOPS)
    return_to_depot: Optional[bool] = False
    start_time_s: Optional[float] = Field(0.0, ge=0.0, allow_inf_nan=False)

    @field_validator("delivery_points")
    @classmethod
    def _unique_order_ids(cls, points: List[GeoDeliveryPoint]) -> List[GeoDeliveryPoint]:
        ids = [p.order_id for p in points]
        if len(set(ids)) != len(ids):
            raise ValueError("order_id trong delivery_points không được trùng lặp")
        return points

class OptimizedStopItem(BaseModel):
    sequence: int
    order_id: str
    lat: float
    lng: float
    arrival_s: float
    complete_s: float
    late: bool

class MultistopResponse(BaseModel):
    total_distance_km: float
    total_duration_min: float
    optimized_sequence: List[str]
    stops: List[OptimizedStopItem]
    source: str
    selection_reason: str
    geometry: Optional[Dict[str, Any]] = None