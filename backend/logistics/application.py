import logging
import math
import os

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from logistics.features.analytics import model_info_api
from logistics.features.places import geocode_api
from logistics.features.routing import compare_api
from logistics.features.tracking import telemetry_api, trips_api

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("logistics.api")
DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
]


def cors_origins() -> list:
    raw = os.environ.get("EXT_CORS_ORIGINS", "")
    origins = [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]
    return origins or list(DEFAULT_CORS_ORIGINS)


def replace_nonfinite(value):
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {key: replace_nonfinite(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [replace_nonfinite(item) for item in value]
    return value


async def unhandled_error(request: Request, exc: Exception):
    logger.exception("Lỗi chưa xử lý ở %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Lỗi hệ thống. Xem log backend để biết chi tiết."})


async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(replace_nonfinite(exc.errors()))})


def health_check():
    return {"status": "ok", "message": "Smart Logs Backend đang hoạt động bình thường"}


def create_app() -> FastAPI:
    app = FastAPI(
        title="Smart Logs ETA API Service",
        description="Hệ thống dự đoán thời gian di chuyển và lựa chọn tuyến giao hàng tối ưu",
        version="1.0.0",
    )
    app.add_exception_handler(Exception, unhandled_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_middleware(
        CORSMiddleware, allow_origins=cors_origins(), allow_credentials=False, allow_methods=["*"], allow_headers=["*"],
    )
    app.get("/health", tags=["Health Check"])(health_check)
    app.include_router(telemetry_api.router, prefix="/api/v1", tags=["Routes & ETA"])
    app.include_router(compare_api.router, prefix="/api/v1", tags=["OSRM - Real Routes"])
    for feature in (geocode_api, model_info_api, trips_api):
        app.include_router(feature.router, prefix="/api/v1")
    return app
