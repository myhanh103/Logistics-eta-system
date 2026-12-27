"""Đăng ký, đăng nhập, người dùng, khách hàng, shipper."""

from fastapi import APIRouter, Depends, Request

from ..core.db import ExtDB
from ..core.ratelimit import login_limiter
from ..schemas.auth import CustomerUpdateIn, LoginIn, RegisterIn, ShipperUpdateIn, StaffUserIn
from ..services import accounts
from .deps import STAFF, current_user, db_dep, guard, require

router = APIRouter()


@router.post("/auth/register", status_code=201, summary="Khách hàng/shipper tự đăng ký")
def register(body: RegisterIn, db: ExtDB = Depends(db_dep)):
    data = body.model_dump(exclude={"role"})
    if body.role == "shipper":
        # Tự đăng ký làm shipper: tạo tài khoản nhưng khoá (is_active=0) cho tới khi nhân viên duyệt.
        shipper_fields = {k: data[k] for k in ("username", "password", "full_name", "phone", "vehicle_id")}
        return guard(accounts.create_user, db, role="shipper", is_active=False, **shipper_fields)
    # Mọi giá trị role khác "shipper" (kể cả "admin"/"staff"/rác/để trống): luôn là khách hàng,
    # kích hoạt ngay — không cho tự đăng ký lên quyền cao hơn dù gửi gì trong body.
    data.pop("vehicle_id", None)
    return guard(accounts.create_user, db, role="customer", is_active=True, **data)


@router.post("/auth/login", summary="Đăng nhập, nhận token")
def login(body: LoginIn, request: Request, db: ExtDB = Depends(db_dep)):
    # Giới hạn theo (tài khoản, IP) chứ không phải theo IP nói chung: chặn dò mật khẩu nhắm vào
    # một tài khoản cụ thể, nhưng không chặn nhiều người dùng khác nhau cùng đăng nhập từ một
    # mạng chung (vd. văn phòng dùng chung NAT).
    client_ip = request.client.host if request.client else "unknown"
    login_limiter.check(f"login:{body.username.lower()}:{client_ip}")
    return guard(accounts.login, db, body.username, body.password)


@router.get("/auth/me", summary="Thông tin tài khoản hiện tại")
def me(user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return guard(accounts.public_user, db, user["user_id"])


@router.post("/users", status_code=201, summary="Admin tạo tài khoản nhân viên/shipper/admin")
def create_staff_user(body: StaffUserIn, user=Depends(require("admin")), db: ExtDB = Depends(db_dep)):
    return guard(accounts.create_user, db, **body.model_dump())


@router.get("/users", summary="Admin xem danh sách tài khoản")
def list_users(user=Depends(require("admin")), db: ExtDB = Depends(db_dep)):
    rows = db.all("SELECT user_id FROM users ORDER BY user_id")
    return [accounts.public_user(db, r["user_id"]) for r in rows]


@router.get("/customers", summary="Nhân viên xem danh sách khách hàng")
def list_customers(user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    rows = db.all("SELECT u.user_id FROM users u JOIN customers c ON c.user_id = u.user_id ORDER BY u.user_id")
    return [accounts.public_user(db, r["user_id"]) for r in rows]


@router.put("/customers/me", summary="Khách hàng cập nhật thông tin và địa chỉ mặc định")
def update_me(body: CustomerUpdateIn, user=Depends(require("customer")), db: ExtDB = Depends(db_dep)):
    return guard(accounts.update_customer, db, user["user_id"], **body.model_dump())


@router.get("/shippers", summary="Nhân viên xem danh sách shipper (mặc định chỉ tài khoản đang hoạt động)")
def list_shippers(include_locked: bool = False, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    where = "" if include_locked else "WHERE u.is_active = 1"
    return db.all(
        f"SELECT s.shipper_id, s.vehicle_id, s.status, u.full_name, u.phone, u.is_active FROM shippers s "
        f"JOIN users u ON u.user_id = s.user_id {where} ORDER BY s.shipper_id")


@router.put("/shippers/{shipper_id}", summary="Nhân viên sửa hồ sơ shipper")
def update_shipper(shipper_id: int, body: ShipperUpdateIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(accounts.update_shipper_profile, db, shipper_id, **body.model_dump())


@router.post("/shippers/{shipper_id}/lock", summary="Khoá tài khoản shipper đang hoạt động (nghỉ việc/vi phạm)")
def lock_shipper(shipper_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(accounts.set_shipper_locked, db, shipper_id, True)


@router.post("/shippers/{shipper_id}/unlock", summary="Mở khoá lại tài khoản shipper")
def unlock_shipper(shipper_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(accounts.set_shipper_locked, db, shipper_id, False)


@router.get("/shippers/{shipper_id}/workload", summary="Tuyến đang chạy + thống kê của một shipper")
def shipper_workload(shipper_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(accounts.shipper_workload, db, shipper_id)


@router.get("/shippers/pending", summary="Nhân viên xem danh sách shipper tự đăng ký, đang chờ duyệt")
def list_pending_shippers(user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(accounts.list_pending_shippers, db)


@router.post("/shippers/{shipper_id}/approve", summary="Nhân viên duyệt shipper tự đăng ký")
def approve_shipper(shipper_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(accounts.approve_shipper, db, shipper_id)


@router.post("/shippers/{shipper_id}/reject", status_code=204, summary="Nhân viên từ chối shipper tự đăng ký")
def reject_shipper(shipper_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    guard(accounts.reject_shipper, db, shipper_id)
