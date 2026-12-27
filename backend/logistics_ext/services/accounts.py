"""Tài khoản, đăng nhập và hồ sơ khách hàng."""

from typing import Any, Dict, Optional

from ..core import security
from ..core.config import MIN_PASSWORD_LEN, USERNAME_RE
from ..core.db import ExtDB, now_iso
from ..core.errors import ExtError


def create_user(db: ExtDB, *, username: str, password: str, role: str, full_name: str,
                phone: Optional[str] = None, vehicle_id: Optional[str] = None,
                address: Optional[str] = None, lat: Optional[float] = None, lng: Optional[float] = None,
                is_active: bool = True) -> Dict[str, Any]:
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
            "INSERT INTO users(username, password_hash, role_id, full_name, phone, is_active, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (username, security.hash_password(password), role_row["role_id"], full_name.strip(), phone,
             1 if is_active else 0, now_iso()),
        )
        uid = cur.lastrowid
        if role == "customer":
            db.execute("INSERT INTO customers(user_id, address, lat, lng) VALUES (?,?,?,?)", (uid, address, lat, lng))
        elif role == "shipper":
            db.execute("INSERT INTO shippers(user_id, vehicle_id) VALUES (?,?)", (uid, vehicle_id.strip()))
    return public_user(db, uid)


def public_user(db: ExtDB, user_id: int) -> Dict[str, Any]:
    u = db.one(
        "SELECT u.user_id, u.username, u.full_name, u.phone, u.is_active, r.role_name AS role "
        "FROM users u JOIN roles r ON r.role_id = u.role_id WHERE u.user_id = ?", (user_id,))
    if not u:
        raise ExtError(404, "Không tìm thấy người dùng")
    u["is_active"] = bool(u["is_active"])
    if u["role"] == "customer":
        u["customer"] = db.one("SELECT customer_id, address, lat, lng FROM customers WHERE user_id = ?", (user_id,))
    if u["role"] == "shipper":
        u["shipper"] = db.one("SELECT shipper_id, vehicle_id, status FROM shippers WHERE user_id = ?", (user_id,))
    return u


def login(db: ExtDB, username: str, password: str) -> Dict[str, Any]:
    row = db.one(
        "SELECT u.user_id, u.password_hash, u.is_active, r.role_name AS role FROM users u "
        "JOIN roles r ON r.role_id = u.role_id WHERE u.username = ?", (username.strip().lower(),))
    # Cùng một thông báo cho sai tên và sai mật khẩu (không lộ tài khoản có tồn tại hay không)
    if not row or not security.verify_password(password, row["password_hash"]):
        raise ExtError(401, "Sai tên đăng nhập hoặc mật khẩu")
    if not row["is_active"]:
        # Khác thông báo trên: người này đã gõ đúng mật khẩu nên không lộ gì thêm khi nói rõ lý do
        # (hiện chỉ xảy ra với shipper tự đăng ký đang chờ duyệt; tài khoản bị khoá cũng rơi vào đây).
        raise ExtError(403, "Tài khoản đang chờ nhân viên duyệt hoặc đã bị khoá.")
    return {"token": security.create_token(row["user_id"], row["role"]), "role": row["role"],
            "user": public_user(db, row["user_id"])}


def list_pending_shippers(db: ExtDB) -> list[Dict[str, Any]]:
    """Shipper tự đăng ký, chưa được nhân viên duyệt (is_active = 0)."""
    rows = db.all(
        "SELECT u.user_id FROM users u JOIN roles r ON r.role_id = u.role_id "
        "WHERE r.role_name = 'shipper' AND u.is_active = 0 ORDER BY u.created_at",
    )
    return [public_user(db, r["user_id"]) for r in rows]


def _pending_shipper_or_404(db: ExtDB, shipper_id: int) -> Dict[str, Any]:
    row = db.one(
        "SELECT u.user_id FROM users u JOIN shippers s ON s.user_id = u.user_id "
        "JOIN roles r ON r.role_id = u.role_id WHERE s.shipper_id = ? AND r.role_name = 'shipper' AND u.is_active = 0",
        (shipper_id,),
    )
    if not row:
        raise ExtError(404, "Không có shipper đang chờ duyệt với mã này")
    return row


def approve_shipper(db: ExtDB, shipper_id: int) -> Dict[str, Any]:
    row = _pending_shipper_or_404(db, shipper_id)
    with db.tx():
        db.execute("UPDATE users SET is_active = 1 WHERE user_id = ?", (row["user_id"],))
    return public_user(db, row["user_id"])


def _active_shipper_or_404(db: ExtDB, shipper_id: int) -> Dict[str, Any]:
    row = db.one(
        "SELECT u.user_id FROM users u JOIN shippers s ON s.user_id = u.user_id "
        "JOIN roles r ON r.role_id = u.role_id WHERE s.shipper_id = ? AND r.role_name = 'shipper'",
        (shipper_id,),
    )
    if not row:
        raise ExtError(404, "Không tìm thấy shipper")
    return row


def set_shipper_locked(db: ExtDB, shipper_id: int, locked: bool) -> Dict[str, Any]:
    """Khoá/mở khoá tài khoản shipper ĐANG HOẠT ĐỘNG (khác approve/reject, dành cho shipper tự
    đăng ký chưa được duyệt lần đầu). Dùng khi shipper nghỉ việc, vi phạm, hoặc cần tạm ngưng."""
    row = _active_shipper_or_404(db, shipper_id)
    with db.tx():
        db.execute("UPDATE users SET is_active = ? WHERE user_id = ?", (0 if locked else 1, row["user_id"]))
    return public_user(db, row["user_id"])


def update_shipper_profile(db: ExtDB, shipper_id: int, *, full_name: Optional[str] = None,
                           phone: Optional[str] = None, vehicle_id: Optional[str] = None) -> Dict[str, Any]:
    row = _active_shipper_or_404(db, shipper_id)
    with db.tx():
        if full_name is not None or phone is not None:
            db.execute("UPDATE users SET full_name = COALESCE(?, full_name), phone = COALESCE(?, phone) "
                      "WHERE user_id = ?", (full_name, phone, row["user_id"]))
        if vehicle_id is not None:
            if not vehicle_id.strip():
                raise ExtError(422, "Shipper cần có mã xe (vehicle_id)")
            db.execute("UPDATE shippers SET vehicle_id = ? WHERE shipper_id = ?", (vehicle_id.strip(), shipper_id))
    return public_user(db, row["user_id"])


def shipper_workload(db: ExtDB, shipper_id: int) -> Dict[str, Any]:
    """Tuyến đang chạy (nếu có) và thống kê cơ bản, giúp nhân viên biết shipper nào đang rảnh/bận
    trước khi phân tuyến mới (bổ sung cho shippers.status vốn chỉ có AVAILABLE/BUSY)."""
    _active_shipper_or_404(db, shipper_id)
    current = db.one(
        "SELECT route_id, status, started_at FROM routes WHERE shipper_id = ? AND status = 'IN_PROGRESS'",
        (shipper_id,),
    )
    counts = db.all("SELECT status, COUNT(*) AS n FROM routes WHERE shipper_id = ? GROUP BY status", (shipper_id,))
    return {
        "shipper_id": shipper_id,
        "current_route": current,
        "route_counts": {c["status"]: c["n"] for c in counts},
    }


def reject_shipper(db: ExtDB, shipper_id: int) -> None:
    row = _pending_shipper_or_404(db, shipper_id)
    with db.tx():
        # Tài khoản đang chờ duyệt chưa từng đăng nhập/giao việc được nên xoá hẳn là an toàn
        # (khác với khoá 1 tài khoản đang hoạt động — không làm vậy ở đây).
        db.execute("DELETE FROM shippers WHERE user_id = ?", (row["user_id"],))
        db.execute("DELETE FROM users WHERE user_id = ?", (row["user_id"],))


def update_customer(db: ExtDB, user_id: int, *, full_name=None, phone=None, address=None, lat=None, lng=None):
    with db.tx():
        if full_name is not None or phone is not None:
            db.execute("UPDATE users SET full_name = COALESCE(?, full_name), phone = COALESCE(?, phone) WHERE user_id = ?",
                       (full_name, phone, user_id))
        db.execute("UPDATE customers SET address = COALESCE(?, address), lat = COALESCE(?, lat), lng = COALESCE(?, lng) "
                   "WHERE user_id = ?", (address, lat, lng, user_id))
    return public_user(db, user_id)
