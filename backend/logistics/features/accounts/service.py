import secrets
import time
from typing import Any, Dict, List, Optional

from logistics.core import security
from logistics.core.config import DEMO_PASSWORD, MIN_PASSWORD_LEN, USERNAME_RE
from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError
from logistics.features.audit_log import audit_service as audit


def create_user(db: ExtDB, *, username: str, password: str, role: str, full_name: str,
                phone: Optional[str] = None, vehicle_id: Optional[str] = None,
                address: Optional[str] = None, lat: Optional[float] = None, lng: Optional[float] = None,
                is_active: bool = True, must_change_password: bool = False, actor: Optional[int] = None) -> Dict[str, Any]:
    username = username.strip().lower()
    if not USERNAME_RE.fullmatch(username):
        raise ExtError(422, "Tên đăng nhập 3-32 ký tự gồm chữ thường, số, '_', '.', '-'")
    if len(password) < MIN_PASSWORD_LEN:
        raise ExtError(422, f"Mật khẩu tối thiểu {MIN_PASSWORD_LEN} ký tự")
    if role == "shipper" and not (vehicle_id or "").strip():
        raise ExtError(422, "Shipper cần có mã xe (vehicle_id)")
    with db.tx():
        if db.one("SELECT 1 FROM users WHERE username = ?", (username,)):
            raise ExtError(409, "Tên đăng nhập đã tồn tại")
        role_row = db.one("SELECT role_id FROM roles WHERE role_name = ?", (role,))
        cur = db.execute(
            "INSERT INTO users(username, password_hash, role_id, full_name, phone, is_active, created_at, pending_approval, must_change_password) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (username, security.hash_password(password), role_row["role_id"], full_name.strip(), phone,
             int(is_active), now_iso(), int(not is_active), int(must_change_password)),
        )
        uid = cur.lastrowid
        if role == "customer":
            db.execute("INSERT INTO customers(user_id, address, lat, lng) VALUES (?,?,?,?)", (uid, address, lat, lng))
        elif role == "shipper":
            db.execute("INSERT INTO shippers(user_id, vehicle_id) VALUES (?,?)", (uid, vehicle_id.strip()))
        if actor is not None:
            audit.record(db, actor, "USER_CREATED", "user", uid, f"{username} ({role})")
    return public_user(db, uid)


def public_user(db: ExtDB, user_id: int) -> Dict[str, Any]:
    u = db.one(
        "SELECT u.user_id, u.username, u.full_name, u.phone, u.is_active, u.pending_approval, r.role_name AS role "
        "FROM users u JOIN roles r ON r.role_id = u.role_id WHERE u.user_id = ?", (user_id,))
    if not u:
        raise ExtError(404, "Không tìm thấy người dùng")
    u["is_active"], u["pending_approval"] = bool(u["is_active"]), bool(u["pending_approval"])
    if u["role"] == "customer":
        u["customer"] = db.one("SELECT customer_id, address, lat, lng FROM customers WHERE user_id = ?", (user_id,))
    if u["role"] == "shipper":
        u["shipper"] = db.one("SELECT shipper_id, vehicle_id, status, shift_hours, accepting FROM shippers WHERE user_id = ?", (user_id,))
        u["shipper"]["accepting"] = bool(u["shipper"]["accepting"])
        u["shipper"]["vehicle"] = db.one("SELECT plate_number, vehicle_type, capacity_kg, status FROM vehicles WHERE assigned_shipper_id = ?",
                                         (u["shipper"]["shipper_id"],))
    return u


def login(db: ExtDB, username: str, password: str) -> Dict[str, Any]:
    row = db.one(
        "SELECT u.user_id, u.password_hash, u.is_active, u.pending_approval, u.must_change_password, r.role_name AS role FROM users u "
        "JOIN roles r ON r.role_id = u.role_id WHERE u.username = ?", (username.strip().lower(),))
    if not row or not security.verify_password(password, row["password_hash"]):
        raise ExtError(401, "Sai tên đăng nhập hoặc mật khẩu")
    if not row["is_active"]:
        raise ExtError(403, "Tài khoản đang chờ quản lý duyệt. Bạn đăng nhập được ngay khi được duyệt." if row["pending_approval"]
                       else "Tài khoản đã bị khoá. Hãy liên hệ quản lý để biết lý do.")
    return {"token": security.create_token(row["user_id"], row["role"]), "role": row["role"],
            "must_change_password": bool(row["must_change_password"]) or password == DEMO_PASSWORD,
            "temporary_password": bool(row["must_change_password"]),
            "user": public_user(db, row["user_id"])}


def _set_password(db: ExtDB, user_id: int, password: str, *, must_change: bool) -> None:
    db.execute("UPDATE users SET password_hash = ?, tokens_valid_after = ?, must_change_password = ? WHERE user_id = ?",
               (security.hash_password(password), time.time(), int(must_change), user_id))


def change_password(db: ExtDB, user: Dict[str, Any], current: str, new: str) -> Dict[str, Any]:
    row = db.one("SELECT password_hash FROM users WHERE user_id = ?", (user["user_id"],))
    if not security.verify_password(current, row["password_hash"]):
        raise ExtError(422, "Mật khẩu hiện tại không đúng")
    if len(new) < MIN_PASSWORD_LEN:
        raise ExtError(422, f"Mật khẩu tối thiểu {MIN_PASSWORD_LEN} ký tự")
    if new in (current, DEMO_PASSWORD):
        raise ExtError(422, "Mật khẩu mới phải khác mật khẩu cũ và khác mật khẩu mẫu")
    with db.tx():
        _set_password(db, user["user_id"], new, must_change=False)
        audit.record(db, user["user_id"], "PASSWORD_CHANGED", "user", user["user_id"])
    return {"token": security.create_token(user["user_id"], user["role"])}


def reset_password(db: ExtDB, actor_id: int, user_id: int) -> Dict[str, Any]:
    target = public_user(db, user_id)
    if user_id == actor_id:
        raise ExtError(409, "Hãy dùng chức năng đổi mật khẩu cho tài khoản của chính bạn")
    temporary = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(10))
    with db.tx():
        _set_password(db, user_id, temporary, must_change=True)
        audit.record(db, actor_id, "PASSWORD_RESET", "user", user_id, target["username"])
    return {"username": target["username"], "temporary_password": temporary}


def write_active(db: ExtDB, actor: Optional[int], target: Dict[str, Any], active: bool) -> None:
    uid = target["user_id"]
    if active:
        db.execute("UPDATE users SET is_active = 1, pending_approval = 0, locked_by_admin = 0 WHERE user_id = ?", (uid,))
        action = "SHIPPER_APPROVED" if target["pending_approval"] else "USER_UNLOCKED"
    else:
        by_admin = db.one("SELECT 1 FROM users u JOIN roles r ON r.role_id = u.role_id WHERE u.user_id = ? AND r.role_name = 'admin'", (actor,))
        db.execute("UPDATE users SET is_active = 0, tokens_valid_after = ?, locked_by_admin = MAX(locked_by_admin, ?) WHERE user_id = ?",
                   (time.time(), int(bool(by_admin)), uid))
        action = "USER_LOCKED"
    audit.record(db, actor, action, "user", uid, target["username"])


def set_active(db: ExtDB, actor_id: int, user_id: int, active: bool) -> Dict[str, Any]:
    target = public_user(db, user_id)
    if user_id == actor_id:
        raise ExtError(409, "Không thể tự khoá tài khoản đang dùng")
    if not active and target["pending_approval"]:
        raise ExtError(409, "Tài khoản đang chờ duyệt: hãy duyệt hoặc từ chối")
    if not active and target["role"] == "shipper" and target["shipper"]["status"] == "BUSY":
        raise ExtError(409, "Shipper đang có tuyến; hãy hủy hoặc hoàn thành tuyến trước khi khoá")
    with db.tx():
        write_active(db, actor_id, target, active)
    return public_user(db, user_id)


def update_profile(db: ExtDB, user_id: int, full_name: str, **phone: Optional[str]) -> Dict[str, Any]:
    with db.tx():
        db.execute("UPDATE users SET full_name = ? WHERE user_id = ?", (full_name, user_id))
        if "phone" in phone:
            db.execute("UPDATE users SET phone = ? WHERE user_id = ?", (phone["phone"], user_id))
        audit.record(db, user_id, "PROFILE_UPDATED", "user", user_id, audit.changes(full_name=full_name, **phone))
    return public_user(db, user_id)


def update_customer(db: ExtDB, user_id: int, *, full_name=None, phone=None, address=None, lat=None, lng=None):
    with db.tx():
        if full_name is not None or phone is not None:
            db.execute("UPDATE users SET full_name = COALESCE(?, full_name), phone = COALESCE(?, phone) WHERE user_id = ?",
                       (full_name, phone, user_id))
        db.execute("UPDATE customers SET address = COALESCE(?, address), lat = COALESCE(?, lat), lng = COALESCE(?, lng) "
                   "WHERE user_id = ?", (address, lat, lng, user_id))
    return public_user(db, user_id)


def list_all_users(db: ExtDB) -> List[Dict[str, Any]]:
    rows = db.all("SELECT user_id FROM users ORDER BY user_id")
    return [public_user(db, r["user_id"]) for r in rows]


def list_customers(db: ExtDB) -> List[Dict[str, Any]]:
    rows = db.all("SELECT u.user_id FROM users u JOIN customers c ON c.user_id = u.user_id ORDER BY u.user_id")
    return [public_user(db, r["user_id"]) for r in rows]
