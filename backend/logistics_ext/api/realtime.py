"""Theo dõi chuyến đi theo thời gian thực qua WebSocket (thay cho polling 10s phía frontend)
và thao tác xoá chuyến (chỉ nhân viên/quản trị — thay cho header X-API-Key tĩnh của hệ thống cũ)."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from ..adapters import legacy_eta
from ..core.errors import ExtError
from .deps import STAFF, require

router = APIRouter()
logger = logging.getLogger("logistics_ext")

WS_POLL_INTERVAL_S = 2.0


@router.websocket("/ws/trips/{trip_id}")
async def trip_status_ws(websocket: WebSocket, trip_id: str) -> None:
    """Đẩy trạng thái chuyến (vị trí xe, ETA, rủi ro trễ) mỗi ~2 giây; chỉ gửi lại khi có thay đổi.
    Không yêu cầu đăng nhập — cùng mức truy cập với GET /api/v1/trips/{id}/status (hệ thống cũ)."""
    await websocket.accept()
    last_payload = None
    try:
        while True:
            try:
                payload = legacy_eta.get_trip_status(trip_id)
            except ExtError as exc:
                await websocket.send_json({"error": exc.detail, "status_code": exc.status})
                if exc.status == 404:
                    await websocket.close(code=1008, reason=exc.detail)  # chuyến không tồn tại/đã bị xoá
                    return
                await asyncio.sleep(WS_POLL_INTERVAL_S)
                continue
            if payload != last_payload:
                await websocket.send_json(payload)
                last_payload = payload
            await asyncio.sleep(WS_POLL_INTERVAL_S)
    except WebSocketDisconnect:
        logger.debug("WS theo dõi chuyến %s: client ngắt kết nối", trip_id)


@router.delete("/trips/{trip_id}", status_code=204, summary="Nhân viên/quản trị xoá một chuyến đi")
def delete_trip(trip_id: str, user=Depends(require(*STAFF))):
    if not legacy_eta.delete_trip(trip_id):
        raise ExtError(404, f"Không tìm thấy chuyến đi có ID: {trip_id}")
