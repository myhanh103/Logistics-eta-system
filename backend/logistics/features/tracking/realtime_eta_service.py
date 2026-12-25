from __future__ import annotations

import logging
import math
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from logistics.core.geo import haversine_km
from logistics.features.tracking.stop_rules import STOP_ARRIVAL_RADIUS_M
from eta_model.inference.route_eta_model import (
    get_model_uncertainty_min,
    get_route_uncertainty_min,
    predict_with_checks,
)
from logistics.features.routing.route_service import get_route_with_error_handling

logger = logging.getLogger(__name__)

SLOW_SPEED_KMH = 10.0
SLOW_PENALTY_MIN = 4.0
FALLBACK_SPEED_KMH = 25.0
ROAD_FACTOR = 1.3
AT_RISK_BUFFER_MIN = 5.0
VN_TZ = timezone(timedelta(hours=7))

SOURCE_ML = "ML_ROUTE_ETA"
SOURCE_OSRM = "OSRM_NO_ML"
SOURCE_FALLBACK = "FALLBACK_HAVERSINE"

CONFIDENCE_SPREAD_MULTIPLIER = {"high": 1.0, "medium": 2.5, "low": 4.0}


def parse_timestamp(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=VN_TZ)


def _osrm_remaining(current: Dict[str, float], stops: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    coords = [(current["lng"], current["lat"])] + [(s["lng"], s["lat"]) for s in stops]
    result = get_route_with_error_handling(coords)
    if not result.get("success"):
        logger.warning("OSRM không tính được đường còn lại: %s", result.get("error"))
        return None
    route = result["routes"][0]
    legs = route.get("legs") or []
    if len(legs) == len(stops):
        leg_list = [(leg["distance"] / 1000.0, leg["duration"] / 60.0) for leg in legs]
    else:
        points = [current] + stops
        straight = [haversine_km(a["lat"], a["lng"], b["lat"], b["lng"]) for a, b in zip(points, points[1:])]
        total = sum(straight)
        shares = [x / total for x in straight] if total > 0 else [1.0 / len(stops)] * len(stops)
        leg_list = [(route["distance"] / 1000.0 * f, route["duration"] / 60.0 * f) for f in shares]
    first_km, first_min = leg_list[0]
    return {
        "legs": leg_list,
        "next": {"distance_km": first_km, "osrm_duration_min": first_min},
        "all": {"distance_km": route["distance"] / 1000.0, "osrm_duration_min": route["duration"] / 60.0},
        "geometry": route.get("geometry"),
    }


def _fallback_remaining(current: Dict[str, float], stops: List[Dict[str, Any]],
                        speed_kmh: float = FALLBACK_SPEED_KMH) -> Dict[str, Any]:
    points = [current] + stops
    legs_km = [
        haversine_km(a["lat"], a["lng"], b["lat"], b["lng"]) * ROAD_FACTOR
        for a, b in zip(points, points[1:])
    ]
    to_min = lambda km: km / speed_kmh * 60.0  # noqa: E731
    return {
        "legs": [(km, to_min(km)) for km in legs_km],
        "next": {"distance_km": legs_km[0], "osrm_duration_min": to_min(legs_km[0])},
        "all": {"distance_km": sum(legs_km), "osrm_duration_min": to_min(sum(legs_km))},
        "geometry": {"type": "LineString", "coordinates": [[p["lng"], p["lat"]] for p in points]},
    }


PACE_PRIOR_KM = 2.0
PACE_SPEED_BOUNDS_KMH = (5.0, 60.0)


def _visit_time(stop: Dict[str, Any]) -> Optional[str]:
    return stop.get("arrived_at") or stop.get("completed_at")


def observed_fallback_speed_kmh(trip: Dict[str, Any]) -> Optional[float]:
    done = [s for s in trip.get("stops", [])
            if s.get("status") in ("COMPLETED", "FAILED", "ARRIVED") and _visit_time(s)]
    if not done or not trip.get("departed_at") or not trip.get("depot"):
        return None
    points = [trip["depot"]] + done
    dist_km = sum(haversine_km(a["lat"], a["lng"], b["lat"], b["lng"]) for a, b in zip(points, points[1:]))
    drive_min = (parse_timestamp(_visit_time(done[-1])) - parse_timestamp(trip["departed_at"])).total_seconds() / 60.0
    drive_min -= sum(_service_min(s) for s in done[:-1])
    prior_min_per_km = ROAD_FACTOR / FALLBACK_SPEED_KMH * 60.0
    min_per_km = (prior_min_per_km * PACE_PRIOR_KM + max(drive_min, 0.0)) / (PACE_PRIOR_KM + dist_km)
    lo, hi = PACE_SPEED_BOUNDS_KMH
    return min(max(ROAD_FACTOR * 60.0 / min_per_km, lo), hi) if min_per_km > 0 else hi


def _service_time_enabled() -> bool:
    return os.environ.get("ETA_SERVICE_TIME", "1").strip() != "0"


def _service_min(stop: Optional[Dict[str, Any]]) -> float:
    value = (stop or {}).get("service_s")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return 0.0
    return max(0.0, float(value)) / 60.0


def _remaining_dwell_min(stop: Optional[Dict[str, Any]], lat: float, lng: float, now: datetime) -> float:
    service = _service_min(stop)
    if service <= 0 or not _visit_time(stop):
        return 0.0
    if haversine_km(lat, lng, stop["lat"], stop["lng"]) * 1000.0 > STOP_ARRIVAL_RADIUS_M:
        return 0.0
    try:
        elapsed = (now - parse_timestamp(_visit_time(stop))).total_seconds() / 60.0
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, service - max(0.0, elapsed))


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
    return "on_time"


def _stop_etas(legs: List[Tuple[float, float]], stops: List[Dict[str, Any]], travel_next: float,
               travel_all: float, extra_min: float, now: datetime, at_current: bool = False) -> List[Dict[str, Any]]:
    cum_km, cum_min, out = [], [], []
    km = mins = 0.0
    for leg_km, leg_min in legs:
        km += leg_km
        mins += leg_min
        cum_km.append(km)
        cum_min.append(mins)
    span = cum_min[-1] - cum_min[0]
    service = 0.0
    for i, stop in enumerate(stops):
        frac = (cum_min[i] - cum_min[0]) / span if span > 0 else (1.0 if i else 0.0)
        eta = travel_next + (travel_all - travel_next) * frac + extra_min + service
        out.append({"order_id": stop.get("order_id"), "eta_min": round(eta, 1),
                    "distance_km": round(cum_km[i], 2), "delay_risk": _delay_risk(eta, now, stop.get("deadline"))})
        if _service_time_enabled() and not (at_current and i == 0):
            service += _service_min(stop)
    return out


def calculate_realtime_eta_and_risk(
    current_lat: float,
    current_lng: float,
    remaining_stops: List[Dict[str, Any]],
    speed_kmh: Optional[float] = None,
    timestamp: str = "2026-11-10T14:30:00Z",
    route_id: Optional[str] = None,
    last_completed_stop: Optional[Dict[str, Any]] = None,
    fallback_speed_kmh: Optional[float] = None,
) -> Dict[str, Any]:
    if not remaining_stops:
        return {
            "remaining_distance_km": 0.0,
            "updated_eta_min": 0.0,
            "remaining_total_distance_km": 0.0,
            "eta_to_last_stop_min": 0.0,
            "stop_etas": [],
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
    ratio_clamped: Optional[bool] = False
    out_of_domain: Optional[bool] = False
    is_peak = now.astimezone(VN_TZ).hour in {7, 8, 9, 15, 16, 17, 18, 19}

    if route is None:
        route = _fallback_remaining(current, remaining_stops, fallback_speed_kmh or FALLBACK_SPEED_KMH)
        source = SOURCE_FALLBACK
        eta_next = route["next"]["osrm_duration_min"]
        eta_all = route["all"]["osrm_duration_min"]
    else:
        for part in (route["next"], route["all"]):
            part["distance_km"] = max(part["distance_km"], 0.05)
            part["osrm_duration_min"] = max(part["osrm_duration_min"], 0.2)
        leg0_km, leg0_min = route["legs"][0]
        route["legs"][0] = (max(leg0_km, 0.05), leg0_min)
        etas, checks = predict_with_checks([route["next"], route["all"]], now)
        if etas is None:
            source = SOURCE_OSRM
            eta_next = route["next"]["osrm_duration_min"]
            eta_all = route["all"]["osrm_duration_min"]
        else:
            source = SOURCE_ML
            eta_next = etas[0]
            free_flow_after_next = route["all"]["osrm_duration_min"] - route["next"]["osrm_duration_min"]
            eta_all = max(etas[1], eta_next + max(free_flow_after_next, 0.0))
            ratio_clamped, out_of_domain, is_peak = checks["ratio_clamped"], checks["out_of_domain"], checks["is_peak"]

    travel_next, travel_all = eta_next, eta_all
    at_current = remaining_stops[0].get("status") == "ARRIVED"
    dwell_min = mid_service_min = 0.0
    if _service_time_enabled():
        dwell_stop = remaining_stops[0] if at_current else last_completed_stop
        dwell_min = _remaining_dwell_min(dwell_stop, current_lat, current_lng, now)
        mid_service_min = sum(_service_min(s) for s in remaining_stops[1 if at_current else 0:-1])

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
    eta_next += dwell_min
    eta_all += dwell_min + mid_service_min

    factors = []
    if is_peak:
        factors.append("Giờ cao điểm")
    if traffic_warning:
        factors.append(f"Tốc độ xe thấp (<{SLOW_SPEED_KMH:.0f} km/h)")
    factors.append(f"Khoảng cách còn lại {round(remaining_km, 2)} km")
    if dwell_min > 0:
        factors.append(f"Đang giao hàng tại điểm hiện tại, còn khoảng {dwell_min:.0f} phút")
    if mid_service_min > 0:
        factors.append(f"ETA điểm cuối gồm {mid_service_min:.0f} phút giao hàng tại các điểm trước đó")
    if ratio_clamped:
        factors.append("Hệ số kẹt xe chạm biên giới hạn")
    if out_of_domain:
        factors.append("Tuyến ngoài vùng dữ liệu huấn luyện")
    domain_unknown = out_of_domain is None or ratio_clamped is None
    if domain_unknown:
        factors.append("Không kiểm tra được tuyến có nằm trong vùng dữ liệu huấn luyện hay không")

    if source == SOURCE_FALLBACK:
        confidence = "low"
        exp_source = "osrm_fallback"
        factors.insert(0, "OSRM không phản hồi, dùng ước lượng đường chim bay")
        if fallback_speed_kmh:
            factors.insert(1, f"Tốc độ ước lượng theo nhịp chạy thực tế của chuyến: {fallback_speed_kmh:.0f} km/h")
    elif source == SOURCE_OSRM:
        confidence = "medium"
        exp_source = "osrm_fallback"
        factors.insert(0, "Model ML chưa sẵn sàng, dùng thời gian OSRM")
    elif ratio_clamped or out_of_domain or domain_unknown:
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
        "stop_etas": _stop_etas(route["legs"], remaining_stops, travel_next, travel_all,
                                (SLOW_PENALTY_MIN if traffic_warning else 0.0) + dwell_min, now, at_current),
        "source": source,
        "delay_risk": _delay_risk(eta_next, now, remaining_stops[0].get("deadline")),
        "traffic_delay_warning": traffic_warning,
        "warning_message": warning_msg,
        "remaining_geometry": route.get("geometry"),
        "eta_explanation": eta_explanation,
    }
