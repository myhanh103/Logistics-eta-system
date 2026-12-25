import logging
import os
from pathlib import Path

from logistics.core.backup import backup_on_start
from logistics.core.config import DEMO_PASSWORD
from logistics.core.db import get_db
from logistics.core.paths import unused_database
from logistics.features.accounts import service as accounts
from logistics.features.tracking import eta_gateway

logger = logging.getLogger("logistics")


def bootstrap_admin() -> None:
    user, pwd = os.environ.get("EXT_ADMIN_USER", "").strip(), os.environ.get("EXT_ADMIN_PASSWORD", "")
    if not user or not pwd:
        return
    db = get_db()
    if db.one("SELECT 1 FROM users WHERE username = ?", (user.lower(),)):
        return
    accounts.create_user(db, username=user, password=pwd, role="admin", full_name="Quản trị hệ thống")
    logger.info("Đã tạo tài khoản admin '%s'", user)


DEMO_ACCOUNTS = (("admin", "Quản trị hệ thống"), ("manager", "Quản lý điều phối"), ("shipper", "Shipper mẫu"),
                 ("customer", "Khách hàng mẫu"))


def bootstrap_demo_accounts() -> None:
    if os.environ.get("EXT_BOOTSTRAP_DEMO", "").strip().lower() not in ("1", "true", "yes"):
        return
    db = get_db()
    for role, full_name in DEMO_ACCOUNTS:
        if db.one("SELECT 1 FROM users WHERE username = ?", (role,)):
            logger.info("Tài khoản '%s' đã có, giữ nguyên mật khẩu hiện tại", role)
            continue
        accounts.create_user(db, username=role, password=DEMO_PASSWORD, role=role, full_name=full_name,
                             vehicle_id="XE-MAU" if role == "shipper" else None)
        logger.info("Đã tạo tài khoản mẫu '%s'", role)


def backup_databases() -> None:
    folder = os.environ.get("EXT_BACKUP_DIR", "").strip()
    if not folder:
        return
    db = get_db()
    try:
        backup_on_start(db, Path(folder), {"logistics_ext.db": db.path, "trips.db": eta_gateway.trip_db_path()},
                        [role for role, _ in DEMO_ACCOUNTS])
    except Exception:
        logger.exception("Không sao lưu được CSDL vào %s", folder)


def log_accounts_status(db=None) -> None:
    db = db or get_db()
    path = db.path if db.path == ":memory:" else str(Path(db.path).resolve())
    n = db.one("SELECT COUNT(*) AS n FROM users")["n"]
    logger.info("CSDL tài khoản: %s (%d tài khoản)", path, n)
    other = None if os.environ.get("EXT_DB_PATH") else unused_database()
    if other:
        logger.warning("Còn một CSDL khác không được dùng: %s. Hệ thống chọn tệp có nhiều tài khoản hơn; "
                       "đặt EXT_DB_PATH nếu muốn dùng tệp kia.", other)
    if n == 0:
        logger.warning(
            "CSDL tài khoản %s chưa có tài khoản nào. Nếu trước đây đã có, kiểm tra EXT_DB_PATH/thư mục chạy. "
            "Để tạo admin đầu tiên, đặt EXT_ADMIN_USER và EXT_ADMIN_PASSWORD rồi khởi động lại.", path)
