
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from requests.exceptions import RequestException

from app.services.osrm_adapter import get_candidate_routes
from eta_model.inference.route_eta_model import model_info, predict_route_etas

# Thuật toán Người 4 (backend/src, đã được đưa vào sys.path trong app/__init__.py)
from route_selector import NoValidRouteError, RouteCandidate, select_route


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

    # BƯỚC 2: Dự báo ETA từng tuyến bằng model ML
    # (eta_model/models/route_eta_model.joblib: ETA = thời gian OSRM x hệ số kẹt xe
    # theo giờ khởi hành). Model lỗi/thiếu -> dùng thời gian OSRM.
    ml_etas = predict_route_etas(routes, payload.departure_time)
    use_ml = ml_etas is not None
    prediction_source = "ml_random_forest" if use_ml else "osrm_fallback_not_ml"

    for index, route in enumerate(routes):
        route["predicted_duration_min"] = (
            ml_etas[index] if use_ml else route["osrm_duration_min"]
        )
        route["prediction_source"] = prediction_source

    # BƯỚC 3: Chuẩn hóa đầu vào cho Người 4
    # route_selector dùng đơn vị giây / mét; ưu tiên eta_ml, thiếu thì dùng eta_osrm.
    candidates = [
        RouteCandidate(
            route_id=route["route_id"],
            eta_ml=ml_etas[index] * 60.0 if use_ml else None,
            eta_osrm=route["osrm_duration_min"] * 60.0,
            distance_m=route["distance_km"] * 1000.0,
        )
        for index, route in enumerate(routes)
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
            "Chọn tuyến có thời gian dự báo ML thấp nhất; "
            "nếu bằng nhau thì xét khoảng cách."
            if use_ml else
            "Model ML chưa sẵn sàng: chọn tuyến có thời gian OSRM thấp nhất; "
            "nếu bằng nhau thì xét khoảng cách."
        ),

        "prediction_source": prediction_source,

        "model": _public_model_info() if use_ml else None
    }


def _public_model_info():
    info = model_info() or {}
    return {
        "version": info.get("version"),
        "trained_at": info.get("trained_at"),
    }
