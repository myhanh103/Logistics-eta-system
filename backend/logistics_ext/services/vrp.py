"""VRP đa xe (P3, audit 12/2026): phân nhiều đơn cho nhiều shipper cùng lúc.

multistop_optimizer (backend/src, code gốc) chỉ tối ưu thứ tự giao cho 1 xe, 1 kho, 3-5 điểm
(vét cạn hoán vị — xem docstring của file đó: MAX_STOPS = 5). Không viết lại hay thay thế bộ tối
ưu đó. Thay vào đó thêm một lớp PHÂN NHÓM phía trên: thuật toán "sweep" (Gillett & Miller, 1974)
— kinh điển, đơn giản cho VRP đa xe không ràng buộc phức tạp — sắp đơn theo góc quét quanh kho rồi
chia thành các nhóm liên tiếp, mỗi nhóm giao cho một shipper. Mỗi nhóm sau đó gọi lại
services.routes.create_route (đã có sẵn: gọi optimizer 1 xe cho thứ tự trong nhóm, ràng buộc tải
trọng P2, ràng buộc khu vực cấm theo loại xe) — không nhân bản logic đã có.
"""

import math
from typing import Any, Dict, List, Optional

from ..adapters import legacy_eta as legacy
from ..core.db import ExtDB
from ..core.errors import ExtError
from .routes import create_route


def _bearing_deg(depot: Dict[str, float], lat: float, lng: float) -> float:
    """Góc quét từ kho tới điểm (độ, 0-360) — xấp xỉ phẳng, đủ dùng để sắp thứ tự quét trong
    phạm vi đô thị (không cần chính xác địa lý toàn cầu)."""
    dy = lat - depot["lat"]
    dx = (lng - depot["lng"]) * math.cos(math.radians(depot["lat"]))
    return math.degrees(math.atan2(dy, dx)) % 360


def plan_multi_vehicle_routes(db: ExtDB, staff_user_id: int, *, order_ids: List[int],
                              depot: Dict[str, float], shipper_ids: Optional[List[int]] = None
                              ) -> Dict[str, Any]:
    if not order_ids:
        raise ExtError(422, "Cần ít nhất một đơn")
    if len(set(order_ids)) != len(order_ids):
        raise ExtError(422, "Danh sách đơn bị trùng")

    orders = []
    for oid in order_ids:
        o = db.one("SELECT * FROM orders WHERE order_id = ?", (oid,))
        if not o:
            raise ExtError(404, f"Không tìm thấy đơn {oid}")
        if o["status"] != "CONFIRMED":
            raise ExtError(409, f"Đơn {o['order_code']} chưa ở trạng thái 'Đã xác nhận'")
        orders.append(o)

    if shipper_ids is not None:
        if len(set(shipper_ids)) != len(shipper_ids):
            raise ExtError(422, "Danh sách shipper bị trùng")
        if not shipper_ids:
            shippers = []
        else:
            placeholders = ",".join("?" * len(shipper_ids))
            shippers = db.all(
                f"SELECT shipper_id FROM shippers WHERE shipper_id IN ({placeholders}) AND status = 'AVAILABLE' "
                "ORDER BY shipper_id", tuple(shipper_ids))
    else:
        shippers = db.all("SELECT shipper_id FROM shippers WHERE status = 'AVAILABLE' ORDER BY shipper_id")
    if not shippers:
        raise ExtError(422, "Không có shipper nào đang rảnh (AVAILABLE) để phân tuyến")
    shipper_id_list = [s["shipper_id"] for s in shippers]

    # Sweep: sắp đơn theo góc quét quanh kho, chia thành các nhóm liên tiếp tối đa
    # max_stops_per_trip (giới hạn của bộ tối ưu 1 xe hiện có), mỗi nhóm 1 shipper.
    max_stop = legacy.max_stops_per_trip()
    sorted_orders = sorted(orders, key=lambda o: _bearing_deg(depot, o["lat"], o["lng"]))
    group_size = min(max_stop, max(1, math.ceil(len(sorted_orders) / len(shipper_id_list))))

    groups: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    for o in sorted_orders:
        if len(cur) >= group_size:
            groups.append(cur)
            cur = []
        cur.append(o)
    if cur:
        groups.append(cur)

    created: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    unassigned: List[str] = []
    for idx, group in enumerate(groups):
        if idx >= len(shipper_id_list):
            # Hết shipper rảnh: các đơn còn lại giữ nguyên CONFIRMED, báo lại cho nhân viên tự xử lý.
            unassigned.extend(o["order_code"] for o in group)
            continue
        sid = shipper_id_list[idx]
        try:
            route = create_route(db, staff_user_id, shipper_id=sid,
                                 order_ids=[o["order_id"] for o in group], depot=depot, optimize=True)
            created.append(route)
        except ExtError as exc:
            # Một nhóm lỗi (vd. vượt tải trọng, vào khu vực cấm) không huỷ các nhóm khác đã tạo
            # thành công (mỗi create_route tự có transaction riêng) — đơn trong nhóm lỗi vẫn giữ
            # CONFIRMED, báo lại lý do để nhân viên tự điều chỉnh (đổi shipper/xe) và thử lại.
            failed.append({"shipper_id": sid, "order_codes": [o["order_code"] for o in group],
                           "reason": exc.detail})

    return {"created_routes": created, "failed_groups": failed, "unassigned_order_codes": unassigned}
