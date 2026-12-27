"""Cầu nối DUY NHẤT sang hệ thống ETA có sẵn (`app/`). Chỉ gọi hàm công khai, không sửa mã nguồn cũ.
Nếu hệ thống cũ đổi giao diện, chỉ file này cần chỉnh."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from app.schemas.gps import GpsIngestRequest
from app.services.realtime_eta_service import parse_timestamp  # noqa: F401  (xuất lại cho các service)
from app.services.trip_state_service import trip_state_service

from ..core.config import MAX_OPTIMIZE_STOPS
from ..core.errors import ExtError

logger = logging.getLogger("logistics_ext")


def max_stops_per_trip() -> int:
    from app.api.v1.trips import _max_stops_per_trip
    return _max_stops_per_trip()


def create_trip(trip_id: str, vehicle_id: str, depot: Dict[str, float], stops: List[Dict[str, Any]]) -> None:
    """Tạo chuyến trong hệ thống ETA cũ (OSRM tính đường dự kiến, lỗi thì dùng đường thẳng)."""
    from app.api.v1.trips import TripCreateRequest, create_trip as create_trip_endpoint
    try:
        create_trip_endpoint(TripCreateRequest.model_validate(
            {"trip_id": trip_id, "vehicle_id": vehicle_id, "depot": depot, "stops": stops}))
    except HTTPException as exc:
        raise ExtError(exc.status_code, str(exc.detail))


def delete_trip(trip_id: str) -> bool:
    """True nếu đã xoá, False nếu trip_id không tồn tại."""
    with trip_state_service.trip_lock(trip_id):
        return trip_state_service.delete_trip(trip_id)


def get_trip_status(trip_id: str) -> Dict[str, Any]:
    """Trạng thái chuyến hiện tại (vị trí, ETA, rủi ro trễ...) — dùng cho cả REST polling cũ và WS mới."""
    from app.api.v1.endpoints import get_trip_status as get_trip_status_endpoint
    try:
        return get_trip_status_endpoint(trip_id).model_dump(mode="json")
    except HTTPException as exc:
        raise ExtError(exc.status_code, str(exc.detail))


def get_trip(trip_id: str) -> Optional[Dict[str, Any]]:
    return trip_state_service.get_trip(trip_id)


def ingest_gps(*, trip_id: str, device_id: str, lat: float, lng: float, speed_kmh: Optional[float], timestamp: str):
    """Kiểm tra hợp lệ GPS, ghi nhận điểm đã giao và tính ETA + rủi ro trễ bằng hệ thống cũ."""
    from app.api.v1.endpoints import ingest_gps_telemetry
    try:
        return ingest_gps_telemetry(GpsIngestRequest(
            trip_id=trip_id, device_id=device_id, lat=lat, lng=lng, speed_kmh=speed_kmh, timestamp=timestamp))
    except HTTPException as exc:
        raise ExtError(exc.status_code, str(exc.detail))


def mark_trip_stop(trip_id: Optional[str], order_code: str, status: str) -> None:
    """Đánh dấu điểm dừng (FAILED/CANCELLED) trong chuyến cũ bằng các hàm công khai của kho trạng thái."""
    if not trip_id:
        return
    with trip_state_service.trip_lock(trip_id):
        trip = trip_state_service.get_trip(trip_id)
        if not trip:
            return
        for s in trip["stops"]:
            if s["order_id"] == order_code:
                s["status"] = status
        if not any(s["status"] == "PENDING" for s in trip["stops"]):
            trip["status"] = "COMPLETED"
        trip_state_service.save(trip)


def append_trip_stop(trip_id: Optional[str], order_code: str, lat: float, lng: float,
                     deadline: Optional[str]) -> None:
    """Thêm một điểm PENDING vào CUỐI danh sách điểm của chuyến cũ (audit 12/2026: đơn mới thêm
    giữa chừng / áp dụng kết quả what-if add_order). Dùng đúng mẫu đã có của mark_trip_stop ở
    trên: lấy chuyến bằng API công khai, sửa dict trip["stops"] trong bộ nhớ, lưu lại bằng
    save() — KHÔNG sửa trip_state_service.py. Nếu muốn chèn ở vị trí khác cuối danh sách, gọi
    reorder_trip_stops() ngay sau. Không raise nếu trip_id không tồn tại/chưa có (im lặng bỏ qua,
    giống mark_trip_stop — tuyến có thể chưa có chuyến trong hệ thống cũ)."""
    if not trip_id:
        return
    with trip_state_service.trip_lock(trip_id):
        trip = trip_state_service.get_trip(trip_id)
        if not trip:
            return
        trip["stops"].append({"order_id": order_code, "lat": lat, "lng": lng, "deadline": deadline,
                              "status": "PENDING"})
        if trip.get("status") == "COMPLETED":
            trip["status"] = "IN_TRANSIT"  # vừa có điểm PENDING mới, không thể coi là đã xong nữa
        trip_state_service.save(trip)


def reorder_trip_stops(trip_id: Optional[str], pending_order_codes: List[str]) -> None:
    """Sắp lại thứ tự các điểm CÒN CHỜ GIAO (PENDING) trong chuyến cũ theo pending_order_codes
    (audit 12/2026). Vá một lỗ hổng có sẵn: trước PR này, duyệt một đề xuất tính lại tuyến
    (reopt_suggestions) chỉ đổi thứ tự trong route_stops (DB mở rộng, dùng để HIỂN THỊ) mà KHÔNG
    đổi thứ tự trong trip["stops"] của hệ thống cũ — nơi process_gps_ping() thực sự dùng để biết
    điểm PENDING nào là "điểm kế tiếp" khi tự động đánh dấu đã giao theo vị trí GPS. Tức là duyệt
    một đề xuất chỉ đổi những gì nhân viên THẤY, không đổi cách hệ thống GPS cũ hoạt động — vá ở
    đây và gọi lại trong services/routes.py (xem apply_stop_sequence) mỗi khi áp dụng một thứ tự
    mới, thay vì sửa trực tiếp trip_state_service.py.

    Các điểm đã COMPLETED/FAILED giữ nguyên trong danh sách (không bị động tới, thứ tự của chúng
    không ảnh hưởng gì tới logic trong process_gps_ping), chỉ sắp lại phần PENDING theo
    pending_order_codes. Nếu tập PENDING hiện tại không khớp pending_order_codes (vd. GPS vừa tự
    hoàn thành một điểm trong lúc đang tính đề xuất) thì bỏ qua an toàn — không áp đặt một thứ tự
    đã lỗi thời, giống cách reopt.decide_suggestion đã kiểm tra phía route_stops."""
    if not trip_id:
        return
    with trip_state_service.trip_lock(trip_id):
        trip = trip_state_service.get_trip(trip_id)
        if not trip:
            return
        pending_by_code = {s["order_id"]: s for s in trip["stops"] if s["status"] == "PENDING"}
        if sorted(pending_by_code) != sorted(pending_order_codes):
            return
        trip["stops"] = [s for s in trip["stops"] if s["status"] != "PENDING"]
        trip["stops"] += [pending_by_code[c] for c in pending_order_codes]
        trip_state_service.save(trip)


def optimize_sequence(depot: Dict[str, float], orders: List[Dict[str, Any]]) -> Optional[List[str]]:
    """Dùng bộ tối ưu của hệ thống cũ (/routes/multistop). Lỗi hoặc ngoài 2..5 điểm: trả None (giữ thứ tự nhập)."""
    if len(orders) > MAX_OPTIMIZE_STOPS or len(orders) < 2:
        return None
    from app.api.v1.endpoints import plan_multistop_route
    from app.schemas.route import MultistopRequest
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
    except Exception as exc:  # noqa: BLE001 - tối ưu chỉ là bước phụ, lỗi thì giữ thứ tự gốc
        logger.warning("Không tối ưu được thứ tự giao, giữ thứ tự nhập: %s", exc)
        return None
