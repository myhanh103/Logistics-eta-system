
import sys
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from requests.exceptions import RequestException

from app.services.osrm_adapter import get_candidate_routes

# Thuật toán Người 4 (backend/src). Các module trong src/ import lẫn nhau
# theo tên trần (vd. `from osrm_client import ...`) nên cần đưa src/ vào sys.path.
_SRC_DIR = Path(__file__).resolve().parents[3] / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from route_selector import NoValidRouteError, RouteCandidate, select_route  # noqa: E402


router = APIRouter()


class Point(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class CompareRequest(BaseModel):
    origin: Point
    destination: Point
    departure_time: datetime


@router.post("/routes/compare")
def compare_routes(payload: CompareRequest):

    # BƯỚC 1: Lấy các tuyến thực tế từ OSRM
    try:
        routes = get_candidate_routes(
            payload.origin.model_dump(),
            payload.destination.model_dump()
        )

    except (RequestException, RuntimeError, ValueError) as error:
        raise HTTPException(
            status_code=502,
            detail=f"Không lấy được tuyến OSRM: {error}"
        )

    if not routes:
        raise HTTPException(
            status_code=502,
            detail="OSRM không trả về tuyến đường."
        )

    # BƯỚC 2: Gắn thời gian OSRM vào dữ liệu
    for route in routes:
        route["predicted_duration_min"] = route[
            "osrm_duration_min"
        ]

        route["prediction_source"] = "osrm_fallback_not_ml"

    # BƯỚC 3: Chuẩn hóa đầu vào cho Người 4
    # route_selector mới dùng đơn vị giây / mét. Chưa có ETA ML nên đưa
    # thời gian OSRM vào eta_osrm (route_selector tự dùng làm fallback).
    candidates = [
        RouteCandidate(
            route_id=route["route_id"],
            eta_osrm=route["predicted_duration_min"] * 60.0,
            distance_m=route["distance_km"] * 1000.0,
        )
        for route in routes
    ]

    # BƯỚC 4: Gọi thuật toán chọn tuyến Người 4
    try:
        selection = select_route(candidates)
    except NoValidRouteError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        )

    # Giữ nguyên định dạng ranking cũ (phút / km) cho frontend
    ranking = [
        {
            "rank": index,
            "route_id": ranked.route_id,
            "distance_km": (
                round(ranked.distance_m / 1000.0, 2)
                if ranked.distance_m is not None else None
            ),
            "predicted_eta_minutes": round(ranked.eta_s / 60.0, 2),
        }
        for index, ranked in enumerate(selection.ranking, start=1)
    ]

    # BƯỚC 5: Trả dữ liệu cho React
    return {
        "recommended_route_id": selection.best.route_id,

        "candidate_routes": routes,

        "ranking": ranking,

        "selection_reason": (
            "Chọn tuyến có thời gian OSRM thấp nhất; "
            "nếu bằng nhau thì xét khoảng cách."
        ),

        "prediction_source": "osrm_fallback_not_ml"
    }
