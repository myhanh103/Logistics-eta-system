
import logging
import math
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# API gốc của Người 5
from app.api.v1.endpoints import router as api_v1_router

# API tích hợp OSRM và thuật toán chọn tuyến Người 4
from app.api.v1.real_routes import router as real_routes_router

# Tìm địa chỉ (Nominatim) và báo cáo đánh giá model
from app.api.v1.geocode import router as geocode_router
from app.api.v1.model_info import router as model_info_router
from app.api.v1.trips import router as trips_router


# ==========================================
# 1. KHỞI TẠO FASTAPI
# ==========================================

app = FastAPI(
    title="Smart Logs ETA API Service",
    description=(
        "Hệ thống dự đoán thời gian di chuyển "
        "và lựa chọn tuyến giao hàng tối ưu"
    ),
    version="1.0.0"
)


def _sanitize_nonfinite_floats(obj):
    if isinstance(obj, float) and not math.isfinite(obj):
        return str(obj)
    if isinstance(obj, dict):
        return {k: _sanitize_nonfinite_floats(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_nonfinite_floats(v) for v in obj]
    return obj


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("app")


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    """Lỗi chưa xử lý: ghi đầy đủ vào log, chỉ trả cho client câu báo chung (không lộ chi tiết nội bộ)."""
    logger.exception("Lỗi chưa xử lý ở %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Lỗi hệ thống. Xem log backend để biết chi tiết."})


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    sanitized = _sanitize_nonfinite_floats(exc.errors())
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(sanitized)})


# ==========================================
# 2. CẤU HÌNH CORS
# Cho phép Frontend React kết nối Backend
# ==========================================

app.add_middleware(
    CORSMiddleware,

    # 5173 là cổng mặc định của `npm run dev` (Vite); 5174 khi 5173 đã bận
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174"
    ],

    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"]
)


# ==========================================
# 3. API KIỂM TRA BACKEND
# ==========================================

@app.get("/health", tags=["Health Check"])
def health_check():
    return {
        "status": "ok",
        "message": (
            "Smart Logs Backend đang "
            "hoạt động bình thường"
        )
    }


# ==========================================
# 4. ĐĂNG KÝ API GỐC - NGƯỜI 5
# ==========================================

app.include_router(
    api_v1_router,
    prefix="/api/v1",
    tags=["Routes & ETA"]
)


# ==========================================
# 5. ĐĂNG KÝ API OSRM + THUẬT TOÁN
# ==========================================

app.include_router(
    real_routes_router,
    prefix="/api/v1",
    tags=["OSRM - Real Routes"]
)

app.include_router(geocode_router, prefix="/api/v1")
app.include_router(model_info_router, prefix="/api/v1")
app.include_router(trips_router, prefix="/api/v1")

# STEP17 ETA demo: separate router; legacy APIs unchanged
from app.api.v1.eta_demo import router as eta_demo_router
app.include_router(eta_demo_router, prefix="/api/v1")
