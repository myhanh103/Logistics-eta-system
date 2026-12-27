"""Phụ thuộc dùng chung: DB, người dùng hiện tại, phân quyền, đổi lỗi nghiệp vụ thành HTTP."""

from typing import Any, Callable, Dict, Optional

from fastapi import Depends, Header, HTTPException

from ..core import security
from ..core.db import ExtDB, get_db
from ..core.errors import ExtError

# "manager" (audit 12/2026) nằm trong nhóm STAFF: cùng quyền thao tác vận hành như staff, chỉ
# khác nhãn vai trò (xem core/db.py: ROLES để biết lý do không tách quyền riêng cho manager/driver).
STAFF = ("admin", "staff", "manager")


def db_dep() -> ExtDB:
    return get_db()


def current_user(authorization: Optional[str] = Header(default=None), db: ExtDB = Depends(db_dep)) -> Dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Thiếu token đăng nhập")
    payload = security.decode_token(authorization[7:].strip())
    if not payload:
        raise HTTPException(401, "Token không hợp lệ hoặc đã hết hạn")
    user = db.one("SELECT u.user_id, u.is_active, r.role_name AS role FROM users u JOIN roles r ON r.role_id = u.role_id "
                  "WHERE u.user_id = ?", (payload["uid"],))
    if not user or not user["is_active"]:
        raise HTTPException(401, "Tài khoản không tồn tại hoặc đã bị khóa")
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
