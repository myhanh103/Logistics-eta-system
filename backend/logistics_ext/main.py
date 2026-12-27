"""Điểm vào mở rộng: nạp ứng dụng ETA có sẵn (không sửa) rồi gắn thêm API và giao diện /ext.

Chạy:  cd backend && uvicorn logistics_ext.main:app --port 8000
Tài khoản admin đầu tiên: đặt EXT_ADMIN_USER và EXT_ADMIN_PASSWORD trước khi chạy (không có mật khẩu mặc định).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.main import app  # ứng dụng ETA gốc, giữ nguyên

from .api import router
from .core.db import get_db
from .core.errors import ExtError
from .services import accounts

logger = logging.getLogger("logistics_ext")


def bootstrap_admin() -> None:
    user, pwd = os.environ.get("EXT_ADMIN_USER", "").strip(), os.environ.get("EXT_ADMIN_PASSWORD", "")
    if not user or not pwd:
        return
    db = get_db()
    if db.one("SELECT 1 FROM users WHERE username = ?", (user.lower(),)):
        return
    accounts.create_user(db, username=user, password=pwd, role="admin", full_name="Quản trị hệ thống")
    logger.info("Đã tạo tài khoản admin '%s'", user)


def bootstrap_staff() -> None:
    """Giống bootstrap_admin: tạo 1 tài khoản "staff" (nhân viên điều phối — xem đơn hàng,
    duyệt/từ chối shipper tự đăng ký) nếu đặt EXT_STAFF_USER/EXT_STAFF_PASSWORD trước khi chạy.
    Không có mặc định: role này đủ quyền để không nên tự bật khi không được yêu cầu rõ ràng."""
    user, pwd = os.environ.get("EXT_STAFF_USER", "").strip(), os.environ.get("EXT_STAFF_PASSWORD", "")
    if not user or not pwd:
        return
    db = get_db()
    if db.one("SELECT 1 FROM users WHERE username = ?", (user.lower(),)):
        return
    accounts.create_user(db, username=user, password=pwd, role="staff", full_name="Nhân viên điều phối")
    logger.info("Đã tạo tài khoản staff '%s'", user)


DEMO_USERNAME = "demo"
DEMO_PASSWORD = "demo12345"


def bootstrap_demo_customer() -> None:
    """Tài khoản demo cho nút "Vào nhanh" ở trang đăng nhập — role customer (quyền thấp nhất),
    thông tin không bí mật, chỉ để người dùng thử nhanh giao diện mà không cần tự đăng ký trước."""
    db = get_db()
    if db.one("SELECT 1 FROM users WHERE username = ?", (DEMO_USERNAME,)):
        return
    accounts.create_user(db, username=DEMO_USERNAME, password=DEMO_PASSWORD, role="customer", full_name="Tài khoản Demo")


@app.exception_handler(ExtError)
async def _ext_error(request: Request, exc: ExtError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


app.include_router(router)  # phải gắn trước mount tĩnh để /ext/api/* không bị mount che
app.mount("/ext", StaticFiles(directory=str(Path(__file__).parent / "web"), html=True), name="ext-ui")
bootstrap_admin()
bootstrap_staff()
bootstrap_demo_customer()


# ==========================================
# PHỤC VỤ FRONTEND ĐÃ BUILD (chạy 1 local thay vì 2)
# Sau khi `npm run build` ở frontend/, bật lại backend (uvicorn logistics_ext.main:app)
# là đủ: http://127.0.0.1:8000 vừa có giao diện chính vừa có API /api/v1/* và /ext/*.
# Mount này PHẢI ở cuối cùng (sau /api/v1/*, /ext/*) vì StaticFiles(html=True) ở "/"
# là catch-all — gắn trước sẽ che mất các route phía trên. Nếu chưa build (frontend/dist
# chưa tồn tại, ví dụ đang code frontend với `npm run dev` để có hot-reload), backend bỏ
# qua bước này và chỉ phục vụ API như trước.
# ==========================================

_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(_FRONTEND_DIST), html=True), name="frontend")
