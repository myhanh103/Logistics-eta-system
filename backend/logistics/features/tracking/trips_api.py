from __future__ import annotations

import hmac
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator

from logistics.features.tracking.realtime_eta_service import parse_timestamp
from logistics.features.tracking.trip_replay_service import planned_route, replay_points
from logistics.features.tracking.trip_state_service import (
    OPEN_STOP_STATUSES, SAMPLE_TRIP, apply_stop_outcome, invalidate_live_eta, trip_state_service,
)

router = APIRouter(tags=["Trips"])
VN_TZ = timezone(timedelta(hours=7))


MAX_STOPS_PER_TRIP = max(1, int(os.environ.get("MAX_STOPS_PER_TRIP", "20")))
_TRIP_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def _max_stops_per_trip() -> int:
    try:
        return max(1, int(os.environ.get("MAX_STOPS_PER_TRIP", str(MAX_STOPS_PER_TRIP))))
    except ValueError:
        return MAX_STOPS_PER_TRIP


class LatLng(BaseModel):
    lat: float = Field(..., ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(..., ge=-180, le=180, allow_inf_nan=False)


class TripStopIn(LatLng):
    order_id: str = Field(..., min_length=1)
    deadline: Optional[str] = Field(None, description="Hạn giao, ISO 8601, vd. 2026-12-01T18:00:00+07:00")
    service_s: Optional[float] = Field(None, ge=0.0, le=86400.0, allow_inf_nan=False,
                                       description="Thời gian giao hàng dự kiến tại điểm (giây)")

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
    vehicle_id: str = Field("TRUCK_01", min_length=1, max_length=64)
    depot: LatLng
    stops: List[TripStopIn] = Field(..., min_length=1, description="Theo thứ tự giao")

    @field_validator("stops")
    @classmethod
    def _check_max_stops(cls, value: List[TripStopIn]) -> List[TripStopIn]:
        limit = _max_stops_per_trip()
        if len(value) > limit:
            raise ValueError(f"Số điểm dừng tối đa cho một chuyến là {limit} (nhận {len(value)})")
        return value

    @field_validator("trip_id")
    @classmethod
    def _check_trip_id(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not _TRIP_ID_RE.fullmatch(value):
            raise ValueError("trip_id chỉ chấp nhận [A-Za-z0-9_.-], độ dài 1-64")
        return value

    @field_validator("vehicle_id")
    @classmethod
    def _check_vehicle_id(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("vehicle_id không được để trống")
        return stripped


class TripSummary(BaseModel):
    trip_id: str
    vehicle_id: str
    status: str
    stops_total: int
    stops_completed: int
    is_simulation: bool = Field(False, description="Chuyến dùng để chạy mô phỏng, không phải chuyến giao thật")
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
        "is_simulation": trip["trip_id"] == SAMPLE_TRIP["trip_id"],
        "created_at": trip.get("created_at"),
        "updated_at": trip.get("updated_at"),
    }


def _get_or_404(trip_id: str) -> Dict[str, Any]:
    trip = trip_state_service.get_trip(trip_id)
    if not trip:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy chuyến đi có ID: {trip_id}")
    return trip


def _ensure_planned_route(trip: Dict[str, Any]) -> Dict[str, Any]:
    if not trip.get("planned_geometry"):
        plan = planned_route(trip["depot"], trip["stops"])
        trip["planned_geometry"] = plan["geometry"]
        trip["planned_source"] = plan["source"]
        trip_state_service.save(trip)
    return trip


@router.post("/trips", response_model=TripCreateResponse, status_code=status.HTTP_201_CREATED,
             summary="Tạo chuyến đi từ kết quả tối ưu giao nhiều điểm")
def create_trip(payload: TripCreateRequest):
    return create_trip_with_plan(payload)


def create_trip_with_plan(payload: TripCreateRequest, plan: Optional[Dict[str, Any]] = None):
    order_ids = [s.order_id for s in payload.stops]
    if len(set(order_ids)) != len(order_ids):
        raise HTTPException(status_code=422, detail="Mã đơn (order_id) trong chuyến bị trùng")
    trip_id = (payload.trip_id or "").strip() or datetime.now(VN_TZ).strftime("TRIP_%Y%m%d_%H%M%S")
    if trip_state_service.get_trip(trip_id):
        raise HTTPException(status_code=409, detail=f"Chuyến {trip_id} đã tồn tại")

    stops = [s.model_dump() for s in payload.stops]
    plan = plan or planned_route(payload.depot.model_dump(), stops)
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
def delete_trip(
    trip_id: str,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
):
    expected_key = os.environ.get("API_KEY", "").strip()
    allow_insecure = os.environ.get("ALLOW_INSECURE_DELETE", "").strip() == "1"
    if expected_key:
        if not x_api_key or not hmac.compare_digest(x_api_key, expected_key):
            raise HTTPException(status_code=401, detail="Thiếu hoặc sai X-API-Key")
    elif not allow_insecure:
        raise HTTPException(
            status_code=401,
            detail="DELETE /trips yêu cầu cấu hình API_KEY (hoặc ALLOW_INSECURE_DELETE=1 cho dev/test)",
        )
    with trip_state_service.trip_lock(trip_id):
        deleted = trip_state_service.delete_trip(trip_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy chuyến đi có ID: {trip_id}")


@router.post("/trips/{trip_id}/reset", response_model=TripSummary, summary="Đưa chuyến về lúc xuất phát")
def reset_trip(trip_id: str):
    _get_or_404(trip_id)
    with trip_state_service.trip_lock(trip_id):
        return _summary(trip_state_service.reset_trip(trip_id))


@router.post("/trips/{trip_id}/stops/{order_id}/deliver", response_model=TripSummary,
             summary="Xác nhận đã giao một điểm (GPS tới điểm chỉ là 'đã tới')")
def deliver_stop(trip_id: str, order_id: str):
    _get_or_404(trip_id)
    with trip_state_service.trip_lock(trip_id):
        trip = trip_state_service.get_trip(trip_id)
        stop = next((s for s in trip["stops"] if s["order_id"] == order_id), None)
        if stop is None:
            raise HTTPException(status_code=404, detail=f"Chuyến {trip_id} không có điểm {order_id}")
        if stop["status"] not in OPEN_STOP_STATUSES:
            raise HTTPException(status_code=409, detail=f"Điểm {order_id} đã kết thúc ({stop['status']})")
        apply_stop_outcome(trip, order_id, "COMPLETED", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        invalidate_live_eta(trip)
        trip_state_service.save(trip)
        return _summary(trip)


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
