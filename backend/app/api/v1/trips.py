"""
Quản lý chuyến đi (bổ sung cho /gps/ingest và /trips/{id}/status trong endpoints.py):

  POST   /trips              tạo chuyến từ kết quả "Giao nhiều điểm" (thứ tự đã tối ưu)
  GET    /trips              danh sách chuyến đã lưu
  DELETE /trips/{id}         xóa chuyến
  POST   /trips/{id}/reset   đưa chuyến về lúc xuất phát
  GET    /trips/{id}/replay  điểm GPS mô phỏng dọc đường dự kiến (để phát lại trên web)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator

from app.services.realtime_eta_service import parse_timestamp
from app.services.trip_replay_service import planned_route, replay_points
from app.services.trip_state_service import trip_state_service

router = APIRouter(tags=["Trips"])
VN_TZ = timezone(timedelta(hours=7))


class LatLng(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)


class TripStopIn(LatLng):
    order_id: str = Field(..., min_length=1)
    deadline: Optional[str] = Field(None, description="Hạn giao, ISO 8601, vd. 2026-12-01T18:00:00+07:00")

    @field_validator("deadline")
    @classmethod
    def _check_deadline(cls, value):
        if value:
            try:
                parse_timestamp(value)
            except ValueError:
                raise ValueError("deadline phải theo định dạng ISO 8601")
        return value or None


class TripCreateRequest(BaseModel):
    trip_id: Optional[str] = Field(None, description="Bỏ trống để backend tự đặt mã")
    vehicle_id: str = "TRUCK_01"
    depot: LatLng
    stops: List[TripStopIn] = Field(..., min_length=1, description="Theo thứ tự giao")


class TripSummary(BaseModel):
    trip_id: str
    vehicle_id: str
    status: str
    stops_total: int
    stops_completed: int
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class TripCreateResponse(TripSummary):
    planned_distance_km: Optional[float] = None
    planned_osrm_duration_min: Optional[float] = None
    planned_source: str
    message: str


class ReplayResponse(BaseModel):
    trip_id: str
    source: str
    simulated: bool = True
    points: List[Dict[str, Any]]
    note: str


def _summary(trip: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "trip_id": trip["trip_id"],
        "vehicle_id": trip["vehicle_id"],
        "status": trip["status"],
        "stops_total": len(trip["stops"]),
        "stops_completed": sum(s["status"] == "COMPLETED" for s in trip["stops"]),
        "created_at": trip.get("created_at"),
        "updated_at": trip.get("updated_at"),
    }


def _get_or_404(trip_id: str) -> Dict[str, Any]:
    trip = trip_state_service.get_trip(trip_id)
    if not trip:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy chuyến đi có ID: {trip_id}")
    return trip


def _ensure_planned_route(trip: Dict[str, Any]) -> Dict[str, Any]:
    """Chuyến cũ (vd. TRIP_101) chưa có đường dự kiến thì tính và lưu lại."""
    if not trip.get("planned_geometry"):
        plan = planned_route(trip["depot"], trip["stops"])
        trip["planned_geometry"] = plan["geometry"]
        trip["planned_source"] = plan["source"]
        trip_state_service.save(trip)
    return trip


@router.post("/trips", response_model=TripCreateResponse, status_code=status.HTTP_201_CREATED,
             summary="Tạo chuyến đi từ kết quả tối ưu giao nhiều điểm")
def create_trip(payload: TripCreateRequest):
    order_ids = [s.order_id for s in payload.stops]
    if len(set(order_ids)) != len(order_ids):
        raise HTTPException(status_code=422, detail="Mã đơn (order_id) trong chuyến bị trùng")
    trip_id = (payload.trip_id or "").strip() or datetime.now(VN_TZ).strftime("TRIP_%Y%m%d_%H%M%S")
    if trip_state_service.get_trip(trip_id):
        raise HTTPException(status_code=409, detail=f"Chuyến {trip_id} đã tồn tại")

    stops = [s.model_dump() for s in payload.stops]
    plan = planned_route(payload.depot.model_dump(), stops)
    trip = trip_state_service.create_trip(
        trip_id=trip_id,
        vehicle_id=payload.vehicle_id,
        depot=payload.depot.model_dump(),
        stops=stops,
        planned_geometry=plan["geometry"],
    )
    trip["planned_source"] = plan["source"]
    trip_state_service.save(trip)
    return TripCreateResponse(
        **_summary(trip),
        planned_distance_km=plan["distance_km"],
        planned_osrm_duration_min=plan["osrm_duration_min"],
        planned_source=plan["source"],
        message=f"Đã tạo chuyến {trip_id} với {len(stops)} điểm giao.",
    )


@router.get("/trips", response_model=List[TripSummary], summary="Danh sách chuyến đã lưu")
def list_trips():
    return [_summary(t) for t in trip_state_service.list_trips()]


@router.delete("/trips/{trip_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Xóa chuyến")
def delete_trip(trip_id: str):
    with trip_state_service.trip_lock(trip_id):
        deleted = trip_state_service.delete_trip(trip_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy chuyến đi có ID: {trip_id}")


@router.post("/trips/{trip_id}/reset", response_model=TripSummary, summary="Đưa chuyến về lúc xuất phát")
def reset_trip(trip_id: str):
    _get_or_404(trip_id)
    with trip_state_service.trip_lock(trip_id):
        return _summary(trip_state_service.reset_trip(trip_id))


@router.get("/trips/{trip_id}/replay", response_model=ReplayResponse,
            summary="Điểm GPS mô phỏng dọc đường dự kiến (phát lại chuyến)")
def get_replay(trip_id: str, step_m: float = Query(200.0, ge=50, le=2000)):
    with trip_state_service.trip_lock(trip_id):
        trip = _ensure_planned_route(_get_or_404(trip_id))
    return ReplayResponse(
        trip_id=trip_id,
        source=trip.get("planned_source") or "OSRM",
        points=replay_points(trip["planned_geometry"], trip["stops"], step_m=step_m),
        note="Dữ liệu GPS mô phỏng dọc đường dự kiến, không phải vị trí xe thật.",
    )
