from pydantic import BaseModel
from typing import Any, Optional, List, Dict
from app.schemas.gps import EtaExplanation

class TripStatusResponse(BaseModel):
    trip_id: str
    vehicle_id: str
    status: str
    last_known_location: Optional[Dict[str, float]]
    last_timestamp: Optional[str]
    completed_stops: List[str]
    remaining_stops: List[str]
    current_next_stop: Optional[str]
    remaining_distance_km: float          # tới điểm giao tiếp theo
    updated_eta_min: float                # ETA tới điểm giao tiếp theo (phút)
    delay_risk: str
    # Bổ sung tuần 5 (có giá trị sau khi nhận GPS đầu tiên)
    eta_source: Optional[str] = None      # ML_ROUTE_ETA | OSRM_NO_ML | FALLBACK_HAVERSINE
    remaining_total_distance_km: Optional[float] = None   # qua tất cả điểm chưa giao
    eta_to_last_stop_min: Optional[float] = None
    remaining_geometry: Optional[Dict[str, Any]] = None   # GeoJSON LineString đường còn lại
    planned_geometry: Optional[Dict[str, Any]] = None     # đường dự kiến kho -> các điểm (chuyến tạo bằng POST /trips)
    stops: List[Dict[str, Any]] = []      # [{order_id, lat, lng, status}]
    eta_explanation: Optional[EtaExplanation] = None