from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import HTTPException

from logistics.features.analytics.model_info_api import METRICS_PATH as ETA_REPORT_PATH
from logistics.features.tracking.gps_schemas import GpsIngestRequest
from logistics.features.tracking.realtime_eta_service import (  # noqa: F401
    AT_RISK_BUFFER_MIN, SLOW_PENALTY_MIN, SLOW_SPEED_KMH, _delay_risk as delay_risk, parse_timestamp,
)
from logistics.features.tracking.trip_state_service import (  # noqa: F401
    OPEN_STOP_STATUSES, eta_stops, invalidate_live_eta, trip_state_service,
)

from logistics.features.routing.multistop_optimizer import (  # noqa: F401
    CostConfig, GeoStop, NoFeasibleOrderError, Stop, evaluate_order, matrices_from_osrm, optimize, replan,
)
from logistics.features.routing.osrm_client import OsrmClient, OsrmConfig, OsrmError, OsrmUnavailableError  # noqa: F401
from logistics.features.tracking.delay_risk_detector import (  # noqa: F401
    AlertConfig, OrderProgress, ReoptConfig, assess, decide_reoptimization,
)
from logistics.features.routing.osrm_config import motorbike_url, vehicle_routing  # noqa: F401
from logistics.features.routing.osrm_config import osrm_base_url, osrm_max_attempts, osrm_timeout_s, osrm_urlopen  # noqa: F401
from logistics.core.geo import distance_to_segment_m  # noqa: F401

from logistics.core.config import MAX_OPTIMIZE_STOPS
from logistics.core.errors import ExtError

logger = logging.getLogger("logistics")


def osrm_client() -> OsrmClient:
    return OsrmClient(OsrmConfig.from_sources(base_url=osrm_base_url(), max_attempts=osrm_max_attempts(),
                                              timeout_s=osrm_timeout_s()), opener=osrm_urlopen)


def trip_db_path() -> str:
    return trip_state_service.db_path


def max_stops_per_trip() -> int:
    from logistics.features.tracking.trips_api import _max_stops_per_trip
    return _max_stops_per_trip()


def plan_trip(depot: Dict[str, float], stops: List[Dict[str, Any]]) -> Dict[str, Any]:
    from logistics.features.tracking.trip_replay_service import planned_route
    return planned_route(depot, stops)


def route_options(origin: Dict[str, float], destination: Dict[str, float], at: datetime) -> List[Dict[str, Any]]:
    from fastapi import HTTPException
    from logistics.features.routing.compare_api import CompareRequest, compare_routes
    try:
        r = compare_routes(CompareRequest(origin=origin, destination=destination, departure_time=at))
    except HTTPException as exc:
        logger.warning("Không lấy được các đường để chọn: %s", exc.detail)
        return []
    return [{"route_id": c["route_id"], "distance_km": c["distance_km"], "duration_min": round(c["predicted_duration_min"], 1),
             "geometry": c["geometry"], "recommended": c["route_id"] == r["recommended_route_id"]} for c in r["candidate_routes"]]


def forecast_run(depot: Dict[str, float], stops: List[Dict[str, Any]], at: datetime) -> Dict[str, Any]:
    from logistics.features.tracking import realtime_eta_service as rt
    from logistics.features.tracking.trip_replay_service import replay_points
    eta = rt.calculate_realtime_eta_and_risk(depot["lat"], depot["lng"], stops, timestamp=at.isoformat())
    return {**eta, "points": replay_points(eta["remaining_geometry"], stops, 150.0),
            "service_min": [rt._service_min(s) if rt._service_time_enabled() else 0.0 for s in stops]}


def congestion_ratio(duration_s: float, distance_m: float, at: datetime) -> Optional[float]:
    from eta_model.inference.route_eta_model import predict_route_etas
    if duration_s <= 0 or distance_m <= 0:
        return None
    minutes = duration_s / 60.0
    etas = predict_route_etas([{"distance_km": distance_m / 1000.0, "osrm_duration_min": minutes}], at)
    return etas[0] / minutes if etas else None


def create_trip(trip_id: str, vehicle_id: str, depot: Dict[str, float], stops: List[Dict[str, Any]],
                plan: Optional[Dict[str, Any]] = None) -> None:
    from logistics.features.tracking.trips_api import TripCreateRequest, create_trip_with_plan
    try:
        create_trip_with_plan(TripCreateRequest.model_validate(
            {"trip_id": trip_id, "vehicle_id": vehicle_id, "depot": depot, "stops": stops}), plan)
    except HTTPException as exc:
        raise ExtError(exc.status_code, str(exc.detail))


def delete_trip(trip_id: str) -> bool:
    with trip_state_service.trip_lock(trip_id):
        return trip_state_service.delete_trip(trip_id)


def get_trip_status(trip_id: str) -> Dict[str, Any]:
    from logistics.features.tracking.telemetry_api import get_trip_status as get_trip_status_endpoint
    try:
        return get_trip_status_endpoint(trip_id).model_dump(mode="json")
    except HTTPException as exc:
        raise ExtError(exc.status_code, str(exc.detail))


def list_trips() -> List[Dict[str, Any]]:
    from logistics.features.tracking.trips_api import list_trips as list_trips_endpoint
    return list_trips_endpoint()


def get_trip(trip_id: str) -> Optional[Dict[str, Any]]:
    return trip_state_service.get_trip(trip_id)


def get_trip_fields(trip_id: str, keys) -> Optional[Dict[str, Any]]:
    return trip_state_service.get_trip_fields(trip_id, keys)


def ingest_gps(*, trip_id: str, device_id: str, lat: float, lng: float, speed_kmh: Optional[float], timestamp: str):
    from logistics.features.tracking.telemetry_api import ingest_gps_telemetry
    try:
        return ingest_gps_telemetry(GpsIngestRequest(
            trip_id=trip_id, device_id=device_id, lat=lat, lng=lng, speed_kmh=speed_kmh, timestamp=timestamp))
    except HTTPException as exc:
        raise ExtError(exc.status_code, str(exc.detail))


def sync_trip_stops(trip_id: Optional[str], read_route: Callable[[], Optional[Dict[str, Any]]]) -> None:
    if not trip_id:
        return
    with trip_state_service.trip_lock(trip_id):
        trip = trip_state_service.get_trip(trip_id)
        route = read_route() if trip else None
        if not trip or route is None:
            return

        def snapshot():
            return trip.get("status"), [(s["order_id"], s["status"], s.get("completed_at")) for s in trip["stops"]]
        before = snapshot()
        by_code = {s["order_id"]: s for s in trip["stops"]}
        closed, open_ = [], []
        for r in route["stops"]:
            code, status = r["order_code"], r["status"]
            stop = by_code.pop(code, None)
            if stop is None:
                if status == "CANCELLED":
                    continue
                stop = {"order_id": code, "lat": r["lat"], "lng": r["lng"], "deadline": r["deadline"],
                        "service_s": r["service_s"], "status": "PENDING"}
            if status == "PENDING":
                if stop["status"] not in OPEN_STOP_STATUSES:
                    stop["status"] = "PENDING"
                    stop.pop("completed_at", None)
                open_.append(stop)
                continue
            stop["status"] = status
            if status != "CANCELLED":
                stop["completed_at"] = r["completed_at"]
            closed.append(stop)
        closed_ids, old_ids = {id(s) for s in closed}, {id(s) for s in trip["stops"]}
        kept = [s for s in trip["stops"] if id(s) in closed_ids or s["order_id"] in by_code]
        trip["stops"] = kept + [s for s in closed if id(s) not in old_ids] + open_
        if route["cancelled"]:
            for s in trip["stops"]:
                if s["status"] in OPEN_STOP_STATUSES:
                    s["status"] = "CANCELLED"
            trip["status"] = "CANCELLED"
        elif not any(s["status"] in OPEN_STOP_STATUSES for s in trip["stops"]):
            trip["status"] = "COMPLETED"
        elif trip.get("status") == "COMPLETED":
            trip["status"] = "IN_TRANSIT"
        if snapshot() != before:
            invalidate_live_eta(trip)
            trip_state_service.save(trip)


def optimize_sequence(depot: Dict[str, float], orders: List[Dict[str, Any]]) -> Optional[List[str]]:
    if len(orders) > MAX_OPTIMIZE_STOPS or len(orders) < 2:
        return None
    from logistics.features.tracking.telemetry_api import plan_multistop_route
    from logistics.features.routing.schemas import MultistopRequest
    now = datetime.now(timezone.utc)
    points = []
    for o in orders:
        pt = {"order_id": o["order_code"], "lat": o["lat"], "lng": o["lng"], "service_s": o["service_s"]}
        if o["deadline"]:
            pt["deadline_s"] = max(0.0, (parse_timestamp(o["deadline"]) - now).total_seconds())
        points.append(pt)
    try:
        req = MultistopRequest.model_validate({"depot": depot, "delivery_points": points, "return_to_depot": False,
                                               "start_time_s": 0.0})
        return list(plan_multistop_route(req).optimized_sequence)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Không tối ưu được thứ tự giao, giữ thứ tự nhập: %s", exc)
        return None


def eta_report_summary() -> Dict[str, Optional[float]]:
    try:
        report = json.loads(ETA_REPORT_PATH.read_text(encoding="utf-8"))
        return {"training_trips": report["rows"],
                "eta_error_min": report["metrics"]["time_split"]["overall"]["rf_new_ratio"]["mae_min"]}
    except (OSError, ValueError, KeyError, TypeError):
        logger.warning("Không đọc được báo cáo model ETA %s", ETA_REPORT_PATH, exc_info=True)
        return {"training_trips": None, "eta_error_min": None}
