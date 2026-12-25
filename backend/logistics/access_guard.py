import json
import re

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from logistics.core.db import get_db
from logistics.core.deps import current_user
from logistics.core.errors import ExtError
from logistics.core.ratelimit import geocode_limiter
from logistics.features.delivery_routes import routes_service
from logistics.features.tracking import eta_gateway

_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_TRIP_PATH = re.compile(r"^/api/v1/trips/([^/]+)(?:/reset|/stops/[^/]+/deliver)?/?$")
_TRIP_READ = re.compile(r"^/api/v1/trips(?:/([^/]+).*)?/?$")


def _read_trips(authorization, trip_id):
    db = get_db()
    user = current_user(authorization, db)
    if not trip_id:
        return routes_service.visible_trips(db, user, eta_gateway.list_trips())
    routes_service.check_trip_access(db, user, trip_id)
    return None


async def guard_trip_api(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/v1/geocode/"):
        try:
            geocode_limiter.check(request.client.host if request.client else "unknown")
        except ExtError as exc:
            return JSONResponse(status_code=exc.status, content={"detail": exc.detail})
    read = request.method == "GET" and _TRIP_READ.match(path)
    if read:
        try:
            trips = await run_in_threadpool(_read_trips, request.headers.get("authorization"), (read.group(1) or "").strip())
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        except ExtError as exc:
            return JSONResponse(status_code=exc.status, content={"detail": exc.detail})
        return await call_next(request) if trips is None else JSONResponse(trips)
    if request.method not in _WRITE_METHODS or not (path == "/api/v1" or path.startswith("/api/v1/")):
        return await call_next(request)
    try:
        await run_in_threadpool(current_user, request.headers.get("authorization"), get_db())
    except HTTPException as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    trip_id = None
    m = _TRIP_PATH.match(path)
    if m:
        trip_id = m.group(1)
    elif path.rstrip("/") == "/api/v1/gps/ingest":
        try:
            trip_id = json.loads(await request.body()).get("trip_id")
        except (ValueError, AttributeError):
            pass
    if isinstance(trip_id, str) and await run_in_threadpool(
            get_db().one, "SELECT 1 FROM routes WHERE trip_id = ?", (trip_id.strip(),)):
        return JSONResponse(status_code=409, content={
            "detail": "Chuyến do hệ thống điều phối quản lý, dùng /ext/api"})
    return await call_next(request)
