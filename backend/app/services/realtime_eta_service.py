"""
Tính lại ETA khi nhận GPS mới (POST /api/v1/gps/ingest).

Các bước:
  1. OSRM tính đường còn lại từ vị trí xe, đi lần lượt qua các điểm chưa giao.
     Lấy riêng chặng tới điểm giao tiếp theo và toàn bộ quãng còn lại.
  2. Model ETA (eta_model/models/route_eta_model.joblib, giống POST /routes/compare)
     dự báo thời gian cho từng phần theo giờ hiện tại của tín hiệu GPS:
     ETA = thời gian OSRM x hệ số kẹt xe.
  3. Xe đang chạy chậm (< 10 km/h) khi còn xa điểm giao: cộng thêm 4 phút,
     vì model chỉ biết kẹt xe "thường lệ" theo giờ, không biết kẹt xe lúc này.
  4. Rủi ro trễ: có deadline thì so giờ đến dự kiến với deadline; không có thì
     dùng ngưỡng 20 / 30 phút như trước.

Không có mạng tới OSRM: ước lượng theo đường chim bay (x1.3, 25 km/h).
Model lỗi/thiếu: dùng thời gian OSRM.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from math import asin, cos, radians, sin, sqrt
from typing import Any, Dict, List, Optional

from eta_model.inference.route_eta_model import (
    get_model_uncertainty_min,
    get_route_uncertainty_min,
    inspect_eta_prediction,
    predict_route_etas,
)
from osm.routing.route_service import get_route_with_error_handling

logger = logging.getLogger(__name__)

SLOW_SPEED_KMH = 10.0
SLOW_PENALTY_MIN = 4.0
FALLBACK_SPEED_KMH = 25.0
ROAD_FACTOR = 1.3            # đường thực tế dài hơn đường chim bay
AT_RISK_BUFFER_MIN = 5.0     # đến sát deadline dưới 5 phút -> at_risk
NO_DEADLINE_AT_RISK_MIN = 20.0
NO_DEADLINE_LATE_MIN = 30.0
VN_TZ = timezone(timedelta(hours=7))

SOURCE_ML = "ML_ROUTE_ETA"
SOURCE_OSRM = "OSRM_NO_ML"
SOURCE_FALLBACK = "FALLBACK_HAVERSINE"

# Hệ số nhân sai số MAE tổng quát của model (xem get_model_uncertainty_min) theo từng mức
# confidence, để ra khoảng ETA dự kiến (eta_range_min). Đây là giả định minh hoạ (chưa có đủ dữ
# liệu lịch sử theo từng mức out-of-domain/osrm-fallback để tính multiplier "đúng" bằng thống kê)
# — ghi rõ theo Implementation Rule 16, không phải số đo thực nghiệm. high: model dự báo trong
# vùng huấn luyện, dùng thẳng MAE đo được. medium: ratio bị kẹp biên / ngoài vùng huấn luyện /
# không có model (dùng thời gian OSRM thô) -> sai số thực tế thường lớn hơn MAE đo trên tập ML
# bình thường, nhân rộng hơn. low: không có OSRM, ước lượng đường chim bay -> sai số lớn nhất.
CONFIDENCE_SPREAD_MULTIPLIER = {"high": 1.0, "medium": 2.5, "low": 4.0}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 6371.0 * 2 * asin(sqrt(a))


def parse_timestamp(value: str) -> datetime:
    """ISO -> datetime có múi giờ; chuỗi không có múi giờ coi là giờ Việt Nam."""
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=VN_TZ)


def _osrm_remaining(current: Dict[str, float], stops: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Đường OSRM: vị trí xe -> các điểm chưa giao theo thứ tự. None nếu OSRM lỗi."""
    coords = [(current["lng"], current["lat"])] + [(s["lng"], s["lat"]) for s in stops]
    result = get_route_with_error_handling(coords)
    if not result.get("success"):
        logger.warning("OSRM không tính được đường còn lại: %s", result.get("error"))
        return None
    route = result["routes"][0]
    legs = route.get("legs") or []
    if legs:
        first_km, first_min = legs[0]["distance"] / 1000.0, legs[0]["duration"] / 60.0
    else:  # OSRM không trả legs: chia theo tỷ lệ đường chim bay
        straight = [haversine_km(current["lat"], current["lng"], stops[0]["lat"], stops[0]["lng"])]
        prev = stops[0]
        for s in stops[1:]:
            straight.append(haversine_km(prev["lat"], prev["lng"], s["lat"], s["lng"]))
            prev = s
        share = straight[0] / sum(straight) if sum(straight) > 0 else 1.0
        first_km = route["distance"] / 1000.0 * share
        first_min = route["duration"] / 60.0 * share
    return {
        "next": {"distance_km": first_km, "osrm_duration_min": first_min},
        "all": {"distance_km": route["distance"] / 1000.0, "osrm_duration_min": route["duration"] / 60.0},
        "geometry": route.get("geometry"),
    }


def _fallback_remaining(current: Dict[str, float], stops: List[Dict[str, Any]]) -> Dict[str, Any]:
    points = [current] + stops
    legs_km = [
        haversine_km(a["lat"], a["lng"], b["lat"], b["lng"]) * ROAD_FACTOR
        for a, b in zip(points, points[1:])
    ]
    to_min = lambda km: km / FALLBACK_SPEED_KMH * 60.0  # noqa: E731
    return {
        "next": {"distance_km": legs_km[0], "osrm_duration_min": to_min(legs_km[0])},
        "all": {"distance_km": sum(legs_km), "osrm_duration_min": to_min(sum(legs_km))},
        "geometry": {"type": "LineString", "coordinates": [[p["lng"], p["lat"]] for p in points]},
    }


def _delay_risk(eta_min: float, now: datetime, deadline_iso: Optional[str]) -> str:
    if deadline_iso:
        try:
            deadline = parse_timestamp(deadline_iso)
            slack = (deadline - (now + timedelta(minutes=eta_min))).total_seconds() / 60.0
            if slack < 0:
                return "late"
            return "at_risk" if slack < AT_RISK_BUFFER_MIN else "on_time"
        except ValueError:
            logger.warning("Deadline không đúng định dạng ISO: %s", deadline_iso)
    if eta_min > NO_DEADLINE_LATE_MIN:
        return "late"
    if eta_min > NO_DEADLINE_AT_RISK_MIN:
        return "at_risk"
    return "on_time"


def calculate_realtime_eta_and_risk(
    current_lat: float,
    current_lng: float,
    remaining_stops: List[Dict[str, Any]],
    speed_kmh: Optional[float] = None,
    timestamp: str = "2026-11-10T14:30:00Z",
    route_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    remaining_stops: các điểm chưa giao theo thứ tự, mỗi điểm có lat, lng
    (và có thể có "deadline" ISO). Rỗng = đã giao xong.
    """
    if not remaining_stops:
        return {
            "remaining_distance_km": 0.0,
            "updated_eta_min": 0.0,
            "remaining_total_distance_km": 0.0,
            "eta_to_last_stop_min": 0.0,
            "source": SOURCE_ML,
            "delay_risk": "on_time",
            "traffic_delay_warning": False,
            "warning_message": None,
            "remaining_geometry": None,
            "eta_explanation": {
                "source": "ml",
                "confidence": "high",
                "ratio_clamped": False,
                "factors": ["Đã hoàn thành toàn bộ điểm giao"],
            },
        }

    current = {"lat": current_lat, "lng": current_lng}
    now = parse_timestamp(timestamp)

    route = _osrm_remaining(current, remaining_stops)
    ratio_clamped = False
    out_of_domain = False
    is_peak = now.astimezone(VN_TZ).hour in {7, 8, 9, 15, 16, 17, 18, 19}

    if route is None:
        route = _fallback_remaining(current, remaining_stops)
        source = SOURCE_FALLBACK
        eta_next = route["next"]["osrm_duration_min"]
        eta_all = route["all"]["osrm_duration_min"]
    else:
        # Đường quá ngắn (xe gần tới nơi): OSRM có thể trả 0 -> đặt tối thiểu để model chạy được
        for part in (route["next"], route["all"]):
            part["distance_km"] = max(part["distance_km"], 0.05)
            part["osrm_duration_min"] = max(part["osrm_duration_min"], 0.2)
        etas = predict_route_etas([route["next"], route["all"]], now)
        if etas is None:
            source = SOURCE_OSRM
            eta_next = route["next"]["osrm_duration_min"]
            eta_all = route["all"]["osrm_duration_min"]
        else:
            source = SOURCE_ML
            eta_next, eta_all = etas
            meta = inspect_eta_prediction([route["next"], route["all"]], now)
            ratio_clamped = meta.get("ratio_clamped", False)
            out_of_domain = meta.get("out_of_domain", False)
            is_peak = meta.get("is_peak", is_peak)

    remaining_km = route["next"]["distance_km"]
    traffic_warning = speed_kmh is not None and 0 <= speed_kmh < SLOW_SPEED_KMH and remaining_km > 0.3
    warning_msg = None
    if traffic_warning:
        eta_next += SLOW_PENALTY_MIN
        eta_all += SLOW_PENALTY_MIN
        warning_msg = (
            f"Phát hiện tốc độ di chuyển chậm (<{SLOW_SPEED_KMH:.0f} km/h). "
            f"ETA đã được cộng thêm {SLOW_PENALTY_MIN:.0f} phút."
        )

    factors = []
    if is_peak:
        factors.append("Giờ cao điểm")
    if traffic_warning:
        factors.append(f"Tốc độ xe thấp (<{SLOW_SPEED_KMH:.0f} km/h)")
    factors.append(f"Khoảng cách còn lại {round(remaining_km, 2)} km")
    if ratio_clamped:
        factors.append("Hệ số kẹt xe chạm biên giới hạn")
    if out_of_domain:
        factors.append("Tuyến ngoài vùng dữ liệu huấn luyện")

    if source == SOURCE_FALLBACK:
        confidence = "low"
        exp_source = "osrm_fallback"
        factors.insert(0, "OSRM không phản hồi, dùng ước lượng đường chim bay")
    elif source == SOURCE_OSRM:
        confidence = "medium"
        exp_source = "osrm_fallback"
        factors.insert(0, "Model ML chưa sẵn sàng, dùng thời gian OSRM")
    elif ratio_clamped or out_of_domain:
        confidence = "medium"
        exp_source = "ml"
    else:
        confidence = "high"
        exp_source = "ml"

    eta_explanation: Dict[str, Any] = {
        "source": exp_source,
        "confidence": confidence,
        "ratio_clamped": ratio_clamped,
        "factors": factors,
    }
    uncertainty_min = get_route_uncertainty_min(route_id)
    if uncertainty_min is not None:
        eta_explanation["uncertainty_min"] = uncertainty_min

    # Khoảng ETA số (audit 12/2026): bổ sung cho nhãn confidence low/medium/high ở trên — dùng
    # MAE tổng quát của model (đo trên toàn bộ tập holdout, không gắn route cụ thể, xem
    # get_model_uncertainty_min) nhân hệ số theo mức confidence hiện tại. None nếu thiếu file
    # metrics (model chưa train) -> bỏ qua trường này thay vì bịa số.
    model_mae_min = get_model_uncertainty_min()
    if model_mae_min is not None:
        spread = model_mae_min * CONFIDENCE_SPREAD_MULTIPLIER.get(confidence, 1.0)
        eta_explanation["eta_range_min"] = [
            round(max(0.0, eta_next - spread), 1),
            round(eta_next + spread, 1),
        ]

    return {
        "remaining_distance_km": round(remaining_km, 2),
        "updated_eta_min": round(eta_next, 1),
        "remaining_total_distance_km": round(route["all"]["distance_km"], 2),
        "eta_to_last_stop_min": round(eta_all, 1),
        "source": source,
        "delay_risk": _delay_risk(eta_next, now, remaining_stops[0].get("deadline")),
        "traffic_delay_warning": traffic_warning,
        "warning_message": warning_msg,
        "remaining_geometry": route.get("geometry"),
        "eta_explanation": eta_explanation,
    }
