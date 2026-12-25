from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from logistics.features.tracking.trip_state_service import SAMPLE_TRIP
from logistics.features.tracking import eta_gateway as eta_gateway
from logistics.core.db import ExtDB, get_db
from logistics.core.errors import ExtError
from logistics.features.delivery_routes import routes_service
from logistics.core.deps import STAFF, current_user, db_dep, require

router = APIRouter()
logger = logging.getLogger("logistics")

WS_POLL_INTERVAL_S = 2.0


@router.websocket("/ws/trips/{trip_id}")
async def trip_status_ws(websocket: WebSocket, trip_id: str) -> None:
    parts = [p.strip() for p in websocket.headers.get("sec-websocket-protocol", "").split(",")]
    token = parts[1] if len(parts) == 2 and parts[0] == "bearer" else ""

    def check() -> None:
        db = get_db()
        routes_service.check_trip_access(db, current_user(f"Bearer {token}", db), trip_id)

    try:
        await run_in_threadpool(check)
    except (HTTPException, ExtError):
        await websocket.close(code=1008)
        return
    await websocket.accept(subprotocol="bearer")
    last_payload = None
    try:
        while True:
            try:
                await run_in_threadpool(check)
            except (HTTPException, ExtError) as exc:
                await websocket.close(code=1008, reason=str(exc.detail))
                return
            try:
                payload = eta_gateway.get_trip_status(trip_id)
            except ExtError as exc:
                await websocket.send_json({"error": exc.detail, "status_code": exc.status})
                if exc.status == 404:
                    await websocket.close(code=1008, reason=exc.detail)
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
def delete_trip(trip_id: str, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    if db.one("SELECT 1 FROM routes WHERE trip_id = ? AND status IN ('PLANNED','IN_PROGRESS')", (trip_id,)):
        raise ExtError(409, "Chuyến thuộc một tuyến chưa kết thúc; hãy hủy tuyến trước khi xoá")
    if trip_id == SAMPLE_TRIP["trip_id"]:
        raise ExtError(409, f"{trip_id} là chuyến mô phỏng của hệ thống, không xoá được")
    if not eta_gateway.delete_trip(trip_id):
        raise ExtError(404, f"Không tìm thấy chuyến đi có ID: {trip_id}")
