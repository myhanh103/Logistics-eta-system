import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware

from logistics.access_guard import guard_trip_api
from logistics.application import create_app
from logistics.bootstrap import backup_databases, bootstrap_admin, bootstrap_demo_accounts, log_accounts_status
from logistics.core.db import get_db
from logistics.core.errors import ExtError
from logistics.core.paths import FRONTEND_DIST
from logistics.core.single_worker import ensure_single_worker, release_lock
from logistics.core.validation import explain
from logistics.features.accounts import api as accounts_api
from logistics.features.analytics import api as analytics_api
from logistics.features.audit_log import api as audit_log_api
from logistics.features.delivery_routes import api as delivery_routes_api
from logistics.features.delivery_routes import reopt_api
from logistics.features.dispatch.instant_service import check_unanswered
from logistics.features.fleet import api as fleet_api
from logistics.features.fleet import settings_api, zones_api
from logistics.features.incidents import api as incidents_api
from logistics.features.orders import api as orders_api
from logistics.features.public_site import api as public_site_api
from logistics.features.public_site import health_api
from logistics.features.simulation import api as simulation_api
from logistics.features.tracking import realtime_api

logger = logging.getLogger("logistics")
UNANSWERED_CHECK_S = 30
PORTAL_DIR = Path(__file__).parent / "features" / "portal" / "web"
FEATURE_APIS = (
    accounts_api, orders_api, delivery_routes_api, analytics_api, realtime_api, reopt_api, fleet_api, zones_api,
    settings_api, incidents_api, simulation_api, audit_log_api, health_api, public_site_api,
)

app = create_app()
router = APIRouter(prefix="/ext/api", tags=["Quản lý giao hàng"])
for feature in FEATURE_APIS:
    router.include_router(feature.router)


@app.exception_handler(ExtError)
async def business_error(request: Request, exc: ExtError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": explain(exc.errors())})


@app.exception_handler(OverflowError)
async def number_out_of_range(request: Request, exc: OverflowError):
    return JSONResponse(status_code=422, content={"detail": "Giá trị số hoặc thời gian nằm ngoài khoảng cho phép"})


async def watch_unanswered() -> None:
    while True:
        await asyncio.sleep(UNANSWERED_CHECK_S)
        try:
            await run_in_threadpool(check_unanswered, get_db())
        except Exception:
            logger.exception("Không kiểm được đơn chờ shipper trả lời")


@asynccontextmanager
async def lifespan(_app):
    try:
        lock = ensure_single_worker(get_db().path)
    except RuntimeError as exc:
        logger.error("%s", exc)
        raise
    if os.environ.get("EXT_REOPT_AT_RISK_BUFFER_S"):
        logger.warning("EXT_REOPT_AT_RISK_BUFFER_S không còn tác dụng: đệm at_risk dùng chung AT_RISK_BUFFER_MIN (5 phút)")
    try:
        backup_databases()
        bootstrap_admin()
        bootstrap_demo_accounts()
        log_accounts_status()
        watcher = asyncio.create_task(watch_unanswered())
        try:
            yield
        finally:
            watcher.cancel()
    finally:
        release_lock(lock)


app.user_middleware.append(Middleware(BaseHTTPMiddleware, dispatch=guard_trip_api))
app.user_middleware.append(Middleware(GZipMiddleware, minimum_size=1000, compresslevel=5))
app.router.lifespan_context = lifespan
app.include_router(router)
app.mount("/ext", StaticFiles(directory=str(PORTAL_DIR), html=True), name="portal")
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
