from typing import Any, Dict, List

LABELS = {
    "username": "Tên đăng nhập", "password": "Mật khẩu", "current_password": "Mật khẩu hiện tại", "new_password": "Mật khẩu mới",
    "full_name": "Họ tên", "phone": "Số điện thoại", "address": "Địa chỉ", "role": "Vai trò", "vehicle_id": "Mã xe", "shift_hours": "Giờ làm",
    "items": "Món hàng", "item_name": "Tên hàng", "quantity": "Số lượng", "weight_kg": "Cân nặng", "delivery_address": "Địa chỉ giao",
    "pickup_address": "Địa chỉ lấy hàng", "note": "Ghi chú", "reason": "Lý do", "no_code_reason": "Lý do không có mã", "code": "Mã nhận hàng",
    "recipient_name": "Tên người nhận", "recipient_phone": "Số điện thoại người nhận", "deadline": "Hạn giao", "ready_at": "Giờ bắt đầu nhận",
    "lat": "Vĩ độ", "lng": "Kinh độ", "plate_number": "Biển số", "vehicle_type": "Loại xe", "capacity_kg": "Tải trọng", "status": "Trạng thái",
    "name": "Tên", "radius_m": "Bán kính", "per_km": "Đơn giá mỗi km", "per_hour": "Đơn giá mỗi giờ", "order_ids": "Đơn hàng",
    "shipper_id": "Shipper", "vehicle_types": "Loại xe", "center_lat": "Vĩ độ", "center_lng": "Kinh độ", "q": "Từ tìm kiếm",
}


def _num(x: Any) -> str:
    return str(int(x)) if isinstance(x, float) and x.is_integer() else str(x)


def _said(kind: str, ctx: Dict[str, Any]) -> str:
    if kind == "missing":
        return "còn thiếu"
    if kind == "string_too_short":
        return "không được để trống" if ctx["min_length"] == 1 else f"cần ít nhất {ctx['min_length']} ký tự"
    if kind == "string_too_long":
        return f"tối đa {ctx['max_length']} ký tự"
    if kind == "too_short":
        return f"cần ít nhất {ctx['min_length']} mục"
    if kind == "too_long":
        return f"tối đa {ctx['max_length']} mục"
    if kind == "greater_than_equal":
        return f"phải từ {_num(ctx['ge'])} trở lên"
    if kind == "greater_than":
        return f"phải lớn hơn {_num(ctx['gt'])}"
    if kind == "less_than_equal":
        return f"không được quá {_num(ctx['le'])}"
    if kind.startswith("int_"):
        return "phải là số nguyên"
    if kind.startswith("float_") or kind == "finite_number":
        return "phải là số"
    return "không hợp lệ"


def explain(errors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for e in errors:
        kind, names = e["type"], [x for x in e["loc"][1:] if isinstance(x, str)]
        if kind == "json_invalid":
            msg = "Dữ liệu gửi lên không đọc được"
        elif kind == "value_error":
            msg = str(e["ctx"]["error"])
        else:
            name = names[-1] if names else "Dữ liệu"
            msg = f"{LABELS.get(name, name)}: {_said(kind, e.get('ctx') or {})}"
        out.append({"type": kind, "loc": list(e["loc"]), "msg": msg})
    return out
