from fastapi import APIRouter, Depends, Request

from logistics.core.db import ExtDB
from logistics.core.ratelimit import login_limiter
from logistics.features.accounts.schemas import (
    CustomerUpdateIn, LoginIn, PasswordChangeIn, ProfileIn, RegisterIn, ShipperUpdateIn, StaffUserIn,
)
from logistics.features.accounts import service as accounts
from logistics.features.accounts import shipper_profile_service
from logistics.core.deps import STAFF, current_user, db_dep, guard, require
from logistics.features.dispatch.triggers import guard_then_dispatch

router = APIRouter()


@router.post("/auth/register", status_code=201, summary="Khách hàng/shipper tự đăng ký")
def register(body: RegisterIn, db: ExtDB = Depends(db_dep)):
    data = body.model_dump(exclude={"role"})
    if body.role == "shipper":
        shipper_fields = {k: data[k] for k in ("username", "password", "full_name", "phone", "vehicle_id")}
        return guard(accounts.create_user, db, role="shipper", is_active=False, **shipper_fields)
    data.pop("vehicle_id", None)
    return guard(accounts.create_user, db, role="customer", is_active=True, **data)


@router.post("/auth/login", summary="Đăng nhập, nhận token")
def login(body: LoginIn, request: Request, db: ExtDB = Depends(db_dep)):
    client_ip = request.client.host if request.client else "unknown"
    login_limiter.check(f"login:{body.username.strip().lower()}:{client_ip}")
    return guard(accounts.login, db, body.username, body.password)


@router.get("/auth/me", summary="Thông tin tài khoản hiện tại")
def me(user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return guard(accounts.public_user, db, user["user_id"])


@router.put("/auth/me", summary="Tự sửa họ tên, số điện thoại của mình")
def update_profile(body: ProfileIn, user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    return guard(accounts.update_profile, db, user["user_id"], **body.model_dump(exclude_unset=True))


@router.post("/auth/change-password", summary="Đổi mật khẩu của chính mình; các phiên khác bị đăng xuất")
def change_password(body: PasswordChangeIn, user=Depends(current_user), db: ExtDB = Depends(db_dep)):
    login_limiter.check(f"change-password:{user['user_id']}")
    return guard(accounts.change_password, db, user, body.current_password, body.new_password)


@router.post("/users/{user_id}/reset-password", summary="Quản trị đặt lại mật khẩu, trả mật khẩu tạm một lần")
def reset_password(user_id: int, user=Depends(require("admin")), db: ExtDB = Depends(db_dep)):
    return guard(accounts.reset_password, db, user["user_id"], user_id)


@router.post("/users/{user_id}/lock", summary="Quản trị khoá tài khoản")
def lock_user(user_id: int, user=Depends(require("admin")), db: ExtDB = Depends(db_dep)):
    return guard(accounts.set_active, db, user["user_id"], user_id, False)


@router.post("/users/{user_id}/unlock", summary="Quản trị mở khoá tài khoản")
def unlock_user(user_id: int, user=Depends(require("admin")), db: ExtDB = Depends(db_dep)):
    return guard_then_dispatch(accounts.set_active, db, user["user_id"], user_id, True)


@router.post("/users", status_code=201, summary="Admin tạo tài khoản quản lý/shipper/admin")
def create_staff_user(body: StaffUserIn, user=Depends(require("admin")), db: ExtDB = Depends(db_dep)):
    return guard(accounts.create_user, db, **body.model_dump(), must_change_password=True, actor=user["user_id"])


@router.get("/users", summary="Admin xem danh sách tài khoản")
def list_users(user=Depends(require("admin")), db: ExtDB = Depends(db_dep)):
    return guard(accounts.list_all_users, db)


@router.get("/customers", summary="Nhân viên xem danh sách khách hàng")
def list_customers(user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(accounts.list_customers, db)


@router.put("/customers/me", summary="Khách hàng cập nhật thông tin và địa chỉ mặc định")
def update_me(body: CustomerUpdateIn, user=Depends(require("customer")), db: ExtDB = Depends(db_dep)):
    return guard(accounts.update_customer, db, user["user_id"], **body.model_dump())


@router.get("/shippers", summary="Nhân viên xem danh sách shipper (mặc định chỉ tài khoản đang hoạt động)")
def list_shippers(include_locked: bool = False, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(shipper_profile_service.list_shippers, db, include_locked)


@router.put("/shippers/{shipper_id}", summary="Nhân viên sửa hồ sơ shipper")
def update_shipper(shipper_id: int, body: ShipperUpdateIn, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(shipper_profile_service.update_shipper_profile, db, shipper_id, **body.model_dump(),
                 clear_phone="phone" in body.model_fields_set and body.phone is None, actor=user["user_id"])


@router.post("/shippers/{shipper_id}/lock", summary="Khoá tài khoản shipper đang hoạt động (nghỉ việc/vi phạm)")
def lock_shipper(shipper_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(shipper_profile_service.set_shipper_locked, db, shipper_id, True, user["user_id"])


@router.post("/shippers/{shipper_id}/unlock", summary="Mở khoá lại tài khoản shipper")
def unlock_shipper(shipper_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard_then_dispatch(shipper_profile_service.set_shipper_locked, db, shipper_id, False, user["user_id"])


@router.get("/shippers/{shipper_id}/workload", summary="Tuyến đang chạy + thống kê của một shipper")
def shipper_workload(shipper_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(shipper_profile_service.shipper_workload, db, shipper_id)


@router.get("/shippers/pending", summary="Nhân viên xem danh sách shipper tự đăng ký, đang chờ duyệt")
def list_pending_shippers(user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard(shipper_profile_service.list_pending_shippers, db)


@router.post("/shippers/{shipper_id}/approve", summary="Nhân viên duyệt shipper tự đăng ký")
def approve_shipper(shipper_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    return guard_then_dispatch(shipper_profile_service.approve_shipper, db, shipper_id, user["user_id"])


@router.post("/shippers/{shipper_id}/reject", status_code=204, summary="Nhân viên từ chối shipper tự đăng ký")
def reject_shipper(shipper_id: int, user=Depends(require(*STAFF)), db: ExtDB = Depends(db_dep)):
    guard(shipper_profile_service.reject_shipper, db, shipper_id, user["user_id"])
