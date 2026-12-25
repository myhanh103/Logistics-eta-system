from typing import Any, Callable, Dict, Optional

from fastapi import Depends, HTTPException, Header, Request

from logistics.core import security
from logistics.core.db import ExtDB, get_db
from logistics.core.errors import ExtError

STAFF = ("admin", "manager")


def db_dep() -> ExtDB:
    return get_db()


_TEMPORARY_OK = ("/auth/me", "/auth/change-password")


def current_user(authorization: Optional[str] = Header(default=None), db: ExtDB = Depends(db_dep),
                 request: Request = None) -> Dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Thiếu token đăng nhập")
    payload = security.decode_token(authorization[7:].strip())
    if not payload:
        raise HTTPException(401, "Token không hợp lệ hoặc đã hết hạn")
    user = db.one("SELECT u.user_id, u.is_active, u.tokens_valid_after, u.must_change_password, r.role_name AS role FROM users u JOIN roles r ON r.role_id = u.role_id "
                  "WHERE u.user_id = ?", (payload["uid"],))
    if not user or not user["is_active"]:
        raise HTTPException(401, "Tài khoản đã bị khoá hoặc không còn. Hãy liên hệ quản lý")
    if payload.get("iat", 0) < user["tokens_valid_after"]:
        raise HTTPException(401, "Phiên này đã bị đóng vì mật khẩu vừa đổi hoặc tài khoản từng bị khoá, hãy đăng nhập lại")
    if user["must_change_password"] and not (request and request.url.path.endswith(_TEMPORARY_OK)):
        raise HTTPException(403, "Bạn đang dùng mật khẩu tạm, hãy đổi mật khẩu trước khi tiếp tục")
    return {"user_id": user["user_id"], "role": user["role"]}


def require(*roles: str) -> Callable:
    def dep(user: Dict[str, Any] = Depends(current_user)) -> Dict[str, Any]:
        if user["role"] not in roles:
            raise HTTPException(403, "Vai trò của bạn không được phép thực hiện thao tác này")
        return user
    return dep


def guard(fn: Callable, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ExtError as exc:
        raise HTTPException(exc.status, exc.detail)
