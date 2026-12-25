import logging
import pandas as pd
import requests
from typing import List, Optional
from fastapi import APIRouter, status, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from logistics.core.paths import DATASET_DIR

from logistics.features.routing.schemas import MultistopRequest, MultistopResponse, OptimizedStopItem, Location
from logistics.features.tracking.gps_schemas import GpsPingRequest, GpsPingResponse

from logistics.features.tracking.gps_schemas import GpsIngestRequest, GpsIngestResponse
from logistics.features.tracking.trip_schemas import TripStatusResponse
from logistics.features.routing.osrm_config import (
    before_request, osrm_base_url, osrm_max_attempts, osrm_timeout_s, osrm_urlopen,
)

from logistics.core.geo import haversine_km
from logistics.features.routing.osrm_client import OsrmClient, OsrmConfig, OsrmError
from logistics.features.routing.multistop_optimizer import (
    GeoStop, OptimizerInputError, Stop, optimize, optimize_with_osrm,
)

from logistics.features.tracking.trip_state_service import (
    OPEN_STOP_STATUSES, TripCompletedError, TripNotFoundError, eta_stops, last_completed_stop, trip_state_service,
)
from logistics.features.tracking.realtime_eta_service import (
    calculate_realtime_eta_and_risk, observed_fallback_speed_kmh,
)
from logistics.features.tracking.realtime_eta_service import parse_timestamp as parse_gps_timestamp
from logistics.features.tracking.trip_replay_service import planned_route
from eta_model.inference.route_eta_model import load_model as load_route_eta_model
from logistics.features.routing import osrm_cache

DATA_DIR = DATASET_DIR
logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/routes/multistop",
    response_model=MultistopResponse,
    status_code=status.HTTP_200_OK,
    summary="Tối ưu hóa lộ trình giao hàng đa điểm (1 kho + nhiều điểm)"
)
def plan_multistop_route(payload: MultistopRequest):
    if not payload.delivery_points:
        raise HTTPException(status_code=400, detail="Danh sách điểm giao hàng không được rỗng")

    coords_map = {pt.order_id: (pt.lat, pt.lng) for pt in payload.delivery_points}
    depot_coords = (payload.depot.lat, payload.depot.lng)
    
    geo_stops = [
        GeoStop(
            order_id=pt.order_id,
            lat=pt.lat,
            lon=pt.lng,
            service_s=pt.service_s or 0.0,
            deadline_s=pt.deadline_s
        )
        for pt in payload.delivery_points
    ]

    try:
        osrm_url = osrm_base_url()
        config = OsrmConfig.from_sources(base_url=osrm_url, max_attempts=osrm_max_attempts(), timeout_s=osrm_timeout_s())
        client = OsrmClient(config, opener=osrm_urlopen)

        result = optimize_with_osrm(
            client=client,
            origin=depot_coords,
            geo_stops=geo_stops,
            return_to_depot=payload.return_to_depot or False,
            start_time_s=payload.start_time_s or 0.0
        )
        
        plan = result.optimal
        stop_items = [
            OptimizedStopItem(
                sequence=s.seq,
                order_id=s.order_id,
                lat=coords_map[s.order_id][0],
                lng=coords_map[s.order_id][1],
                arrival_s=round(s.arrival_s, 1),
                complete_s=round(s.complete_s, 1),
                late=s.late
            )
            for s in plan.stops
        ]

        route_geo = None
        try:
            ordered_pts = [{"lat": s.lat, "lng": s.lng} for s in stop_items]
            if payload.return_to_depot:
                ordered_pts.append({"lat": payload.depot.lat, "lng": payload.depot.lng})
            plan_geo = planned_route({"lat": payload.depot.lat, "lng": payload.depot.lng}, ordered_pts)
            if plan_geo.get("source") == "OSRM":
                route_geo = plan_geo.get("geometry")
        except Exception:
            logger.warning("Không lấy được hình học đường cho /routes/multistop", exc_info=True)
            route_geo = None

        return MultistopResponse(
            total_distance_km=round((plan.total_distance_m or 0.0) / 1000.0, 2),
            total_duration_min=round(plan.total_time_s / 60.0, 2),
            optimized_sequence=plan.sequence,
            stops=stop_items,
            source="OSRM_OPTIMIZED",
            selection_reason=f"Thứ tự đã tối ưu qua OSRM Table API ({result.evaluated} hoán vị đã xét).",
            geometry=route_geo,
        )

    except OptimizerInputError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except OsrmError as e:
        nodes_coords = [Location(lat=payload.depot.lat, lng=payload.depot.lng)] + [
            Location(lat=pt.lat, lng=pt.lng) for pt in payload.delivery_points
        ]
        n = len(nodes_coords)
        
        time_matrix = [[0.0] * n for _ in range(n)]
        dist_matrix = [[0.0] * n for _ in range(n)]
        
        for i in range(n):
            for j in range(n):
                if i != j:
                    d_km = haversine_km(nodes_coords[i].lat, nodes_coords[i].lng, nodes_coords[j].lat, nodes_coords[j].lng)
                    d_m = d_km * 1000.0
                    dist_matrix[i][j] = d_m
                    time_matrix[i][j] = d_m / 6.94

        stops_internal = [
            Stop(order_id=pt.order_id, node=idx + 1, service_s=pt.service_s or 0.0, deadline_s=pt.deadline_s)
            for idx, pt in enumerate(payload.delivery_points)
        ]

        try:
            fb_result = optimize(
                time_matrix=time_matrix,
                stops=stops_internal,
                distance_matrix=dist_matrix,
                return_to_depot=payload.return_to_depot or False,
                start_time_s=payload.start_time_s or 0.0
            )
        except OptimizerInputError as ie:
            raise HTTPException(status_code=422, detail=str(ie))
        except Exception as fb_exc:
            logger.exception("Lỗi không lường trước trong nhánh fallback /routes/multistop")
            raise HTTPException(status_code=500, detail=f"Lỗi tối ưu lộ trình: {str(fb_exc)}")
        
        plan = fb_result.optimal
        stop_items = [
            OptimizedStopItem(
                sequence=s.seq,
                order_id=s.order_id,
                lat=coords_map[s.order_id][0],
                lng=coords_map[s.order_id][1],
                arrival_s=round(s.arrival_s, 1),
                complete_s=round(s.complete_s, 1),
                late=s.late
            )
            for s in plan.stops
        ]

        return MultistopResponse(
            total_distance_km=round((plan.total_distance_m or 0.0) / 1000.0, 2),
            total_duration_min=round(plan.total_time_s / 60.0, 2),
            optimized_sequence=plan.sequence,
            stops=stop_items,
            source="FALLBACK_HAVERSINE",
            selection_reason=f"Dùng Fallback Haversine do OSRM không phản hồi ({str(e)})."
        )
    except Exception as e:
        logger.exception("Lỗi không lường trước trong /routes/multistop")
        raise HTTPException(status_code=500, detail=f"Lỗi tối ưu lộ trình: {str(e)}")


class TrafficSummaryItem(BaseModel):
    segment_id: Optional[str] = None
    route_id: str
    segment_name: Optional[str] = None
    road_type: Optional[str] = None
    time_slot: Optional[str] = None
    avg_speed_kmh: float
    min_speed_kmh: float
    max_speed_kmh: float
    observation_count: int

class TrafficSummaryResponse(BaseModel):
    total_records: int
    data: List[TrafficSummaryItem]
    source: str = "TRAFFIC_OBSERVATIONS_CSV"
    data_source: str = "none"
    is_simulated: bool = False
    simulated_ratio: Optional[float] = None
    selection_reason: str


@router.get(
    "/traffic/summary",
    response_model=TrafficSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Tổng hợp dữ liệu giao thông theo đoạn đường/khung giờ"
)
def get_traffic_summary(
    segment_id: Optional[str] = None,
    route_id: Optional[str] = None,
    time_slot: Optional[str] = None
):
    csv_path = DATA_DIR / "traffic_observations.csv"
    segments_path = DATA_DIR / "road_segments.csv"
    
    if not csv_path.exists():
        raise HTTPException(
            status_code=404, 
            detail="Không tìm thấy dữ liệu giao thông (data/traffic_observations.csv)"
        )
        
    try:
        df = pd.read_csv(csv_path)
        df = df[df['observation_level'] == 'segment']
        
        if segments_path.exists():
            seg_df = pd.read_csv(segments_path)
            df = pd.merge(df, seg_df[['segment_id', 'segment_name', 'road_type']], on='segment_id', how='left')
        else:
            df['segment_name'] = "Unknown"
            df['road_type'] = "Unknown"

        if segment_id:
            df = df[df['segment_id'].str.upper() == segment_id.upper()]
        if route_id:
            df = df[df['route_id'].str.upper() == route_id.upper()]
        if time_slot:
            df = df[df['time_slot'].str.lower() == time_slot.lower()]

        if df.empty:
            return TrafficSummaryResponse(
                total_records=0,
                data=[],
                selection_reason="Không tìm thấy bản ghi giao thông thỏa mãn điều kiện lọc."
            )

        grouped = df.groupby(
            ['segment_id', 'segment_name', 'route_id', 'road_type', 'time_slot']
        ).agg(
            avg_speed=('speed_kmh', 'mean'),
            min_speed=('speed_kmh', 'min'),
            max_speed=('speed_kmh', 'max'),
            obs_count=('obs_id', 'count')
        ).reset_index()

        items = []
        for _, row in grouped.iterrows():
            items.append(TrafficSummaryItem(
                segment_id=str(row['segment_id']),
                route_id=str(row['route_id']),
                segment_name=str(row['segment_name']),
                road_type=str(row['road_type']),
                time_slot=str(row['time_slot']),
                avg_speed_kmh=round(float(row['avg_speed']), 2),
                min_speed_kmh=round(float(row['min_speed']), 2),
                max_speed_kmh=round(float(row['max_speed']), 2),
                observation_count=int(row['obs_count'])
            ))

        sim = pd.to_numeric(df['is_simulated'], errors='coerce').fillna(1).astype(bool) if 'is_simulated' in df else None
        ratio = float(sim.mean()) if sim is not None and len(sim) else 1.0
        return TrafficSummaryResponse(
            total_records=len(items),
            data=items,
            data_source="simulated" if ratio == 1.0 else "measured" if ratio == 0.0 else "mixed",
            is_simulated=ratio > 0.0,
            simulated_ratio=round(ratio, 4),
            selection_reason=f"Tổng hợp thành công dữ liệu giao thông cho {len(items)} đoạn đường."
        )
    except (OSError, ValueError, KeyError) as e:
        logger.exception("Lỗi đọc dữ liệu giao thông")
        raise HTTPException(status_code=500, detail=f"Lỗi đọc dữ liệu giao thông ({e.__class__.__name__}). Xem log backend.")


@router.post(
    "/gps/track",
    response_model=GpsPingResponse,
    status_code=status.HTTP_200_OK,
    deprecated=True,
    summary="Tiếp nhận dữ liệu GPS định vị theo thời gian thực (chỉ xác nhận đã nhận, không lưu)"
)
def track_gps_location(payload: GpsPingRequest):
    return GpsPingResponse(
        status="SUCCESS",
        device_id=payload.device_id,
        message=f"Đã ghi nhận tọa độ ({payload.lat}, {payload.lng}) lúc {payload.timestamp}",
        recorded_at=payload.timestamp
    )


@router.post(
    "/gps/ingest",
    response_model=GpsIngestResponse,
    status_code=status.HTTP_200_OK,
    summary="Tiếp nhận dữ liệu GPS thời gian thực, lưu trạng thái chuyến đi và tính lại ETA"
)
def ingest_gps_telemetry(payload: GpsIngestRequest):
    if not payload.trip_id.strip():
        raise HTTPException(status_code=400, detail="Mã chuyến đi (trip_id) không được để trống")

    try:
        parse_gps_timestamp(payload.timestamp)
    except ValueError:
        raise HTTPException(status_code=422, detail="Timestamp GPS phải theo định dạng ISO 8601, vd. 2026-12-01T17:30:00+07:00")

    with trip_state_service.trip_lock(payload.trip_id):
        return _ingest_locked(payload)


_IGNORED_MESSAGES = {
    "trip_completed": "Chuyến đã hoàn thành",
    "gps_null_island": "Bỏ qua tín hiệu GPS lỗi: toạ độ (0, 0)",
    "gps_outlier_jump": "Bỏ qua tín hiệu GPS bất thường: vị trí nhảy quá xa so với lần trước",
}


def _ingest_locked(payload: GpsIngestRequest) -> GpsIngestResponse:
    try:
        processed = trip_state_service.process_gps_ping(
            trip_id=payload.trip_id,
            lat=payload.lat,
            lng=payload.lng,
            timestamp_str=payload.timestamp,
            device_id=payload.device_id
        )
    except TripNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except TripCompletedError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as ve:
        raise HTTPException(status_code=422, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi hệ thống khi lưu trạng thái chuyến đi: {str(e)}")

    trip = processed["trip"]
    next_stop = processed["next_stop"]
    next_stop_id = next_stop["order_id"] if next_stop else "FINISHED"

    if processed.get("ignored"):
        return GpsIngestResponse(
            status="SUCCESS",
            trip_id=payload.trip_id,
            current_location=trip.get("last_location") or {"lat": payload.lat, "lng": payload.lng},
            next_stop_id=next_stop_id,
            completed_stops=processed["completed_stops"],
            arrived_stops=processed.get("arrived_stops", []),
            remaining_distance_km=trip.get("remaining_distance_km", 0.0),
            updated_eta_min=trip.get("current_eta_min", 0.0),
            delay_risk=trip.get("delay_risk", "on_time"),
            source=trip.get("eta_source") or "IGNORED",
            traffic_delay_warning=False,
            message=_IGNORED_MESSAGES.get(processed.get("reason"), "Bỏ qua tín hiệu GPS"),
            remaining_total_distance_km=trip.get("remaining_total_distance_km", 0.0),
            eta_to_last_stop_min=trip.get("eta_to_last_stop_min", 0.0),
            ignored=True,
            reason=processed.get("reason"),
        )

    remaining_stops = eta_stops(trip, payload.lat, payload.lng)
    eta_res = calculate_realtime_eta_and_risk(
        current_lat=payload.lat,
        current_lng=payload.lng,
        remaining_stops=remaining_stops,
        speed_kmh=payload.speed_kmh,
        timestamp=payload.timestamp,
        last_completed_stop=last_completed_stop(trip),
        fallback_speed_kmh=observed_fallback_speed_kmh(trip),
    )

    trip_state_service.update_live_eta(payload.trip_id, eta_res,
                                       not any(s["status"] in OPEN_STOP_STATUSES for s in trip["stops"]))

    return GpsIngestResponse(
        status="SUCCESS",
        trip_id=payload.trip_id,
        current_location={"lat": payload.lat, "lng": payload.lng},
        next_stop_id=next_stop_id,
        completed_stops=processed["completed_stops"],
        arrived_stops=processed.get("arrived_stops", []),
        remaining_distance_km=eta_res["remaining_distance_km"],
        updated_eta_min=eta_res["updated_eta_min"],
        delay_risk=eta_res["delay_risk"],
        source=eta_res["source"],
        traffic_delay_warning=eta_res["traffic_delay_warning"],
        message=eta_res["warning_message"] or "Cập nhật vị trí và tính lại ETA thành công.",
        remaining_total_distance_km=eta_res["remaining_total_distance_km"],
        eta_to_last_stop_min=eta_res["eta_to_last_stop_min"],
        eta_explanation=eta_res.get("eta_explanation"),
    )


@router.get(
    "/trips/{trip_id}/status",
    response_model=TripStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy trạng thái chuyến đi hiện tại cho Frontend Polling"
)
def get_trip_status(trip_id: str):
    trip = trip_state_service.get_trip(trip_id)
    if not trip:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dữ liệu chuyến đi có ID: {trip_id}")

    completed = [s["order_id"] for s in trip["stops"] if s["status"] == "COMPLETED"]
    remaining = [s["order_id"] for s in trip["stops"] if s["status"] in OPEN_STOP_STATUSES]
    loc = trip.get("last_location") or {}
    upcoming = eta_stops(trip, loc["lat"], loc["lng"]) if loc else []
    current_next = upcoming[0]["order_id"] if upcoming else (remaining[0] if remaining else "COMPLETED_ALL")

    return TripStatusResponse(
        trip_id=trip["trip_id"],
        vehicle_id=trip["vehicle_id"],
        status=trip["status"],
        last_known_location=trip["last_location"],
        last_timestamp=trip["last_timestamp"],
        completed_stops=completed,
        arrived_stops=[s["order_id"] for s in trip["stops"] if s["status"] == "ARRIVED"],
        remaining_stops=remaining,
        current_next_stop=current_next,
        remaining_distance_km=trip.get("remaining_distance_km", 0.0),
        updated_eta_min=trip.get("current_eta_min", 0.0),
        delay_risk=trip.get("delay_risk", "on_time"),
        eta_source=trip.get("eta_source"),
        remaining_total_distance_km=trip.get("remaining_total_distance_km"),
        eta_to_last_stop_min=trip.get("eta_to_last_stop_min"),
        remaining_geometry=trip.get("remaining_geometry"),
        planned_geometry=trip.get("planned_geometry"),
        stops=[
            {"order_id": s["order_id"], "lat": s["lat"], "lng": s["lng"], "status": s["status"]}
            for s in trip["stops"]
        ],
        eta_explanation=trip.get("eta_explanation"),
    )


@router.get("/health/ready", summary="Kiểm tra mức sẵn sàng của hệ thống (model, OSRM, chuyến, cache)")
def health_ready():
    model_loaded = load_route_eta_model() is not None
    osrm_url = osrm_base_url().rstrip("/")
    osrm_reachable = False
    try:
        resp = requests.get(
            f"{osrm_url}/route/v1/driving/106.7009,10.7769;106.7064,10.7843",
            params={"overview": "false"},
            timeout=1.5,
            headers=before_request(osrm_url),
        )
        osrm_reachable = resp.status_code == 200
    except requests.RequestException:
        osrm_reachable = False

    active_trips = sum(
        1 for t in trip_state_service.list_trips() if t.get("status") in ("PLANNED", "IN_TRANSIT")
    )
    osrm_cache_size = osrm_cache.stats().get("size", 0)

    ready = model_loaded and osrm_reachable
    payload = {
        "status": "ready" if ready else "degraded",
        "model_loaded": model_loaded,
        "osrm_reachable": osrm_reachable,
        "active_trips": active_trips,
        "osrm_cache_size": osrm_cache_size,
    }
    return JSONResponse(status_code=200 if ready else 503, content=payload)
