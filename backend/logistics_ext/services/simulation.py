"""What-if simulation (audit 12/2026, Phase 2.H): cho nhân viên/shipper xem trước tác động của
một kịch bản lên các điểm CÒN LẠI của một tuyến, mà KHÔNG đổi gì trong dữ liệu thật (route_stops,
reopt_suggestions...) — chỉ đọc và tính toán bằng OSRM + multistop_optimizer (backend/src, code
gốc, chỉ import không sửa), y hệt cách services/reopt.py đã làm với luồng GPS thật.

3 kịch bản hỗ trợ trong bản đầu tiên này (khớp các ví dụ "A" trong bản yêu cầu):
  - vehicle_delay : xe trễ X phút ngay bây giờ -> ETA/trễ hạn các điểm còn lại thay đổi ra sao,
                    GIỮ NGUYÊN thứ tự hiện có (không phải lúc nào trễ cũng đáng đảo thứ tự).
  - remove_order  : bỏ một điểm khỏi tuyến (vd. khách huỷ) -> các điểm còn lại nhanh hơn bao nhiêu.
  - add_order     : thêm một điểm giả định (toạ độ + hạn chót) -> tìm vị trí chèn TỐT NHẤT trong
                    các điểm còn lại (dùng multistop_optimizer.optimize, không chỉ chèn vào cuối)
                    và cho biết tổng thời gian/số đơn trễ thay đổi ra sao.

CHƯA làm trong bản này (ghi rõ để không ai tưởng đã có): "đổi shipper/xe cho một đơn" và "xe
không còn khả dụng" — cả hai đụng tới NHIỀU tuyến/shipper cùng lúc, phức tạp hơn hẳn so với mô
phỏng một tuyến đơn lẻ, để lại cho một đợt sau.

"Apply" (audit 12/2026, bản sau — xem apply_simulation dưới): thực sự đổi route_stops +
trip["stops"] của hệ thống cũ theo đúng kết quả đã mô phỏng ở trên. PR trước ghi rằng việc này
cần sửa trip_state_service.py/trip_tracker.py (code gốc) vì hệ thống cũ "khởi tạo danh sách điểm
cố định lúc tạo chuyến, không có cách đổi giữa chừng" — tìm hiểu lại thì đây là nhận định SAI: 2
hàm công khai sẵn có (get_trip(), save()) cho phép đọc/sửa/lưu trip["stops"] từ bên ngoài, và
mark_trip_stop() (adapters/legacy_eta.py) đã làm đúng việc này cho đổi STATUS một điểm từ lâu —
chỉ cần làm tương tự cho thêm/sắp lại điểm (xem append_trip_stop/reorder_trip_stops cùng file),
không cần sửa trip_state_service.py/trip_tracker.py chút nào. apply_simulation() dưới dùng lại
các hàm đó (qua routes.apply_stop_sequence, và mark_trip_stop() có sẵn cho remove_order — xem lý
do bên dưới) để commit kết quả remove_order/add_order đã mô phỏng. vehicle_delay vẫn không có gì
để áp dụng (không đổi thứ tự), gọi apply cho scenario này trả 422.

remove_order qua apply_simulation CHỈ áp dụng được cho tuyến CHƯA bắt đầu giao (PLANNED) — giống
hệt quy tắc có sẵn của orders.cancel_assigned_stop (không phải giới hạn mới đặt ra ở đây): đơn đã
ASSIGNED không có transition hợp lệ nào về lại CONFIRMED trong lifecycle.TRANSITIONS, và rút một
đơn khỏi xe ĐANG chạy là quyết định vận hành cần qua báo sự cố (exceptions) + nhân viên xử lý thủ
công, không phải một thao tác tự động."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.services.multistop_optimizer import (CostConfig, GeoStop, NoFeasibleOrderError, Stop, evaluate_order,
                                               matrices_from_osrm, optimize)
from app.services.osrm_client import OsrmClient, OsrmConfig, OsrmError
from osm.routing.osrm_config import osrm_base_url, osrm_timeout_s

from ..adapters import legacy_eta as legacy
from ..core.db import ExtDB
from ..core.errors import ExtError
from . import audit
from .lifecycle import set_order_status
from .notifications import notify, order_customer_user
from .routes import _check_capacity, _check_restricted_zones, apply_stop_sequence, get_route

SCENARIOS = ("vehicle_delay", "remove_order", "add_order")

_COST_CFG = CostConfig(late_weight=3.0, time_weight=1.0, risk_margin=0.0, min_improvement=0.0)


def _osrm_client() -> OsrmClient:
    return OsrmClient(OsrmConfig.from_sources(base_url=osrm_base_url(), max_attempts=2, timeout_s=osrm_timeout_s(5.0)))


def _origin(route: Dict[str, Any]) -> tuple:
    """Vị trí bắt đầu tính ETA: vị trí GPS mới nhất nếu tuyến đang chạy và đã có GPS, ngược lại
    kho hàng (tuyến chưa bắt đầu, hoặc đã bắt đầu nhưng chưa gửi điểm GPS nào)."""
    if route.get("trip_id"):
        trip = legacy.get_trip(route["trip_id"])
        if trip and trip.get("last_location"):
            return (trip["last_location"]["lat"], trip["last_location"]["lng"])
    return (route["depot_lat"], route["depot_lng"])


def _geo_stop(s: Dict[str, Any]) -> GeoStop:
    deadline_s = None
    if s.get("deadline"):
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        deadline_s = max(0.0, (legacy.parse_timestamp(s["deadline"]) - now).total_seconds())
    return GeoStop(s["order_code"], s["lat"], s["lng"], 0.0, deadline_s)


def _plan_to_dict(plan) -> Optional[Dict[str, Any]]:
    if plan is None:
        return None
    return {
        "sequence": plan.sequence,
        "total_time_s": plan.total_time_s,
        "total_distance_m": plan.total_distance_m,
        "late_count": plan.late_count,
        "total_lateness_s": plan.total_lateness_s,
        "stops": [
            {"order_code": r.order_id, "eta_min": round(r.complete_s / 60, 1),
            "deadline_s": r.deadline_s, "late": r.late, "lateness_s": r.lateness_s}
            for r in plan.stops
        ],
    }


def simulate(db: ExtDB, user: Dict[str, Any], route_id: int, *, scenario: str,
            vehicle_delay_min: Optional[float] = None, remove_order_id: Optional[int] = None,
            add_order: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if scenario not in SCENARIOS:
        raise ExtError(422, f"Kịch bản không hợp lệ: {scenario}")
    route = get_route(db, route_id, with_live=False)
    if user["role"] == "shipper" and route["shipper_user_id"] != user["user_id"]:
        raise ExtError(403, "Tuyến này không thuộc về bạn")
    if route["status"] not in ("PLANNED", "IN_PROGRESS"):
        raise ExtError(409, "Tuyến đã kết thúc hoặc đã huỷ, không còn gì để mô phỏng")

    pending = [s for s in route["stops"] if s["status"] == "PENDING"]
    if not pending:
        raise ExtError(409, "Tuyến không còn điểm nào để mô phỏng")
    origin = _origin(route)
    baseline_geo = [_geo_stop(s) for s in pending]

    if scenario == "remove_order":
        if remove_order_id is None:
            raise ExtError(422, "Cần remove_order_id")
        target = next((s for s in pending if s["order_id"] == remove_order_id), None)
        if not target:
            raise ExtError(404, "Đơn này không ở trạng thái chờ giao trên tuyến")
        scenario_geo = [g for g in baseline_geo if g.order_id != target["order_code"]]
        if not scenario_geo:
            raise ExtError(409, "Đây là điểm cuối cùng còn lại, không còn gì để mô phỏng sau khi bỏ")
    elif scenario == "add_order":
        if not add_order or "lat" not in add_order or "lng" not in add_order:
            raise ExtError(422, "Cần add_order gồm lat, lng (và deadline tuỳ chọn)")
        if len(baseline_geo) + 1 > legacy.max_stops_per_trip():
            raise ExtError(422, f"Thêm điểm sẽ vượt giới hạn {legacy.max_stops_per_trip()} điểm/tuyến")
        new_stop = _geo_stop({"order_code": "__NEW__", "lat": add_order["lat"], "lng": add_order["lng"],
                              "deadline": add_order.get("deadline")})
        scenario_geo = baseline_geo + [new_stop]
    else:  # vehicle_delay
        if vehicle_delay_min is None or vehicle_delay_min < 0:
            raise ExtError(422, "Cần vehicle_delay_min >= 0")
        scenario_geo = baseline_geo

    try:
        client = _osrm_client()
        base_tm, base_dm = matrices_from_osrm(client, origin, baseline_geo)
        if scenario_geo is baseline_geo:
            scen_tm, scen_dm = base_tm, base_dm
        else:
            scen_tm, scen_dm = matrices_from_osrm(client, origin, scenario_geo)
    except OsrmError as exc:
        raise ExtError(503, f"Không lấy được dữ liệu OSRM để mô phỏng: {exc}")

    base_stops = [Stop(g.order_id, i + 1, g.service_s, g.deadline_s) for i, g in enumerate(baseline_geo)]
    baseline_plan = evaluate_order(base_stops, base_tm, base_dm, False, 0.0, 0.0, 0)

    if scenario == "vehicle_delay":
        scenario_stops = base_stops
        scenario_plan = evaluate_order(scenario_stops, scen_tm, scen_dm, False, vehicle_delay_min * 60, 0.0, 0)
    elif scenario == "remove_order":
        scenario_stops = [Stop(g.order_id, i + 1, g.service_s, g.deadline_s) for i, g in enumerate(scenario_geo)]
        scenario_plan = evaluate_order(scenario_stops, scen_tm, scen_dm, False, 0.0, 0.0, 0)
    else:  # add_order: tìm thứ tự tốt nhất gồm cả điểm mới, không chỉ chèn vào cuối
        scenario_stops = [Stop(g.order_id, i + 1, g.service_s, g.deadline_s) for i, g in enumerate(scenario_geo)]
        try:
            opt = optimize(scen_tm, scenario_stops, scen_dm, return_to_depot=False, cost=_COST_CFG)
            scenario_plan = opt.optimal
        except NoFeasibleOrderError:
            scenario_plan = None

    baseline = _plan_to_dict(baseline_plan)
    result = _plan_to_dict(scenario_plan)
    delta = None
    if baseline and result:
        delta = {
            "time_s": result["total_time_s"] - baseline["total_time_s"],
            "distance_m": (result["total_distance_m"] - baseline["total_distance_m"])
            if result["total_distance_m"] is not None and baseline["total_distance_m"] is not None else None,
            "late_count": result["late_count"] - baseline["late_count"],
        }
    return {
        "route_id": route_id, "scenario": scenario,
        "baseline": baseline, "result": result, "delta": delta,
        "feasible": result is not None,
    }


def apply_simulation(db: ExtDB, user: Dict[str, Any], route_id: int, *, scenario: str,
                     remove_order_id: Optional[int] = None, add_order_id: Optional[int] = None) -> Dict[str, Any]:
    """Áp dụng THẬT kết quả đã xem trước bằng simulate() — route_stops VÀ trip["stops"] của hệ
    thống cũ đổi theo đúng result.sequence vừa tính (xem docstring module ở đầu file). Tính lại
    từ đầu bằng simulate() ngay tại đây thay vì tin một sequence client gửi từ lần /simulate
    trước đó, để không áp một kết quả đã lỗi thời nếu tuyến vừa đổi (một điểm vừa được GPS tự
    đánh dấu hoàn thành, một đề xuất reopt khác vừa được duyệt...).

    vehicle_delay không đổi thứ tự nên không có gì để áp dụng — 422 (xem docstring module)."""
    if scenario == "vehicle_delay":
        raise ExtError(422, "Kịch bản vehicle_delay không đổi thứ tự điểm, không có gì để áp dụng")
    if scenario not in ("remove_order", "add_order"):
        raise ExtError(422, f"Kịch bản không hợp lệ: {scenario}")

    if scenario == "remove_order":
        if remove_order_id is None:
            raise ExtError(422, "Cần remove_order_id")
        # Xác thực trực tiếp (không gọi simulate()): gỡ một điểm PENDING không cần tính lại bằng
        # OSRM — không nên để việc gỡ đơn phụ thuộc OSRM còn sống hay không khi bản thân thao tác
        # này không cần ETA mới.
        route = get_route(db, route_id, with_live=False)
        if user["role"] == "shipper" and route["shipper_user_id"] != user["user_id"]:
            raise ExtError(403, "Tuyến này không thuộc về bạn")
        if route["status"] != "PLANNED":
            # Giống hệt quy tắc có sẵn của orders.cancel_assigned_stop: CHỈ gỡ được đơn khỏi
            # tuyến CHƯA bắt đầu giao. Tuyến IN_PROGRESS không cho un-assign ở đây (không có
            # transition ASSIGNED -> CONFIRMED hợp lệ trong lifecycle.TRANSITIONS, và việc rút
            # một đơn khỏi xe ĐANG chạy là quyết định vận hành cần qua báo sự cố + nhân viên xử
            # lý thủ công, không phải một cú "gỡ" tự động) — dùng POST .../exceptions thay vào đó.
            raise ExtError(409, "Chỉ gỡ được đơn khỏi tuyến CHƯA bắt đầu giao; với tuyến đang chạy, "
                                "dùng báo sự cố (exceptions) để nhân viên xử lý")
        pending = [s for s in route["stops"] if s["status"] == "PENDING"]
        target = next((s for s in pending if s["order_id"] == remove_order_id), None)
        if not target:
            raise ExtError(404, "Đơn này không ở trạng thái chờ giao trên tuyến")
        # audit 12/2026: trước đây chặn gỡ điểm PENDING cuối cùng (409). Theo yêu cầu, cho phép
        # giống hệt orders.cancel_assigned_stop — gỡ điểm cuối thì coi như hủy luôn cả tuyến
        # (route -> CANCELLED, xe rảnh lại AVAILABLE), nhất quán giữa 2 luồng hủy đơn đã có.
        with db.tx():
            # Đánh dấu CANCELLED, không xoá hẳn — giữ lịch sử, giống hệt cách orders.cancel_order/
            # cancel_assigned_stop đã làm cho việc huỷ đơn đã phân công từ trước tới giờ. Không
            # cần apply_stop_sequence: bớt một điểm không đổi thứ tự TƯƠNG ĐỐI của các điểm còn
            # lại (route_stops lẫn trip["stops"] đều tự giữ nguyên khi bỏ một phần tử), khớp đúng
            # cách simulate() tính remove_order (không gọi optimize, không đảo thứ tự).
            db.execute("UPDATE route_stops SET status = 'CANCELLED' WHERE route_id = ? AND order_id = ?",
                       (route_id, remove_order_id))
            set_order_status(db, remove_order_id, "CANCELLED", user["user_id"],
                             "Gỡ khỏi tuyến (áp dụng kết quả mô phỏng what-if)")
            legacy.mark_trip_stop(route["trip_id"], target["order_code"], "CANCELLED")
            if len(pending) <= 1:
                # Vừa gỡ điểm PENDING cuối cùng -> không còn gì để giao -> hủy cả tuyến, trả xe
                # về rảnh, khớp đúng cách cancel_assigned_stop xử lý trường hợp này.
                db.execute("UPDATE routes SET status = 'CANCELLED' WHERE route_id = ?", (route_id,))
                db.execute("UPDATE shippers SET status = 'AVAILABLE' WHERE shipper_id = "
                           "(SELECT shipper_id FROM routes WHERE route_id = ?)", (route_id,))
            notify(db, order_customer_user(db, remove_order_id), "STATUS_UPDATE", "Đơn hàng đã bị hủy",
                   f"Đơn {target['order_code']} đã bị hủy.", remove_order_id)
            audit.record(db, user["user_id"], "SIMULATION_APPLIED", "route", route_id,
                        f"remove_order: gỡ đơn {target['order_code']}")
        return get_route(db, route_id)

    # add_order: khác /simulate (nhận toạ độ giả định), apply cần một đơn THẬT đã tồn tại để gán
    # vào tuyến ở vị trí mà mô phỏng xác định là tốt nhất.
    if add_order_id is None:
        raise ExtError(422, "Cần add_order_id (đơn đã 'Đã xác nhận', chưa gán tuyến nào)")
    order = db.one("SELECT * FROM orders WHERE order_id = ?", (add_order_id,))
    if not order:
        raise ExtError(404, "Không tìm thấy đơn")
    if order["status"] != "CONFIRMED":
        raise ExtError(409, f"Đơn {order['order_code']} không ở trạng thái 'Đã xác nhận' (có thể đã được gán tuyến khác)")
    route = get_route(db, route_id, with_live=False)
    _check_capacity(db, route["shipper_id"], [s["order_id"] for s in route["stops"]] + [add_order_id])
    _check_restricted_zones(db, route["shipper_id"], {"lat": route["depot_lat"], "lng": route["depot_lng"]}, [order])

    preview = simulate(db, user, route_id, scenario="add_order",
                       add_order={"lat": order["lat"], "lng": order["lng"], "deadline": order["deadline"]})
    if not preview["feasible"]:
        raise ExtError(409, "Không tìm được thứ tự khả thi khi thêm đơn này (vi phạm hạn chót của các điểm khác)")
    sequence = [order["order_code"] if code == "__NEW__" else code for code in preview["result"]["sequence"]]

    with db.tx():
        next_seq = max((s["seq"] for s in route["stops"]), default=0) + 1
        db.execute("INSERT INTO route_stops(route_id, order_id, seq) VALUES (?,?,?)", (route_id, add_order_id, next_seq))
        set_order_status(db, add_order_id, "ASSIGNED", user["user_id"],
                         f"Thêm vào tuyến #{route_id} (áp dụng kết quả mô phỏng what-if)")
        legacy.append_trip_stop(route["trip_id"], order["order_code"], order["lat"], order["lng"], order["deadline"])
        # LƯU Ý: legacy.append_trip_stop() ở trên ghi thẳng vào store riêng của trip_state_service,
        # KHÔNG nằm trong transaction sqlite này nên không tự rollback cùng. apply_stop_sequence()
        # bên dưới vẫn có thể raise ExtError(409) nếu dữ liệu đã cũ (route_stops đổi giữa lúc
        # preview simulate() và lúc apply này) — và nó PHẢI được gọi sau append_trip_stop vì
        # reorder_trip_stops() chỉ áp dụng khi tập PENDING hiện tại khớp đúng sequence (đơn mới
        # phải đã có mặt trong trip["stops"] trước thì mới sắp lại đúng vị trí được). Nếu apply_
        # stop_sequence() raise ở đây, sqlite tx rollback (order quay lại CONFIRMED, route_stops
        # mất dòng vừa thêm) nhưng điểm vừa append ở legacy thì không tự mất — bù lại bằng cách
        # đánh dấu CANCELLED (mẫu "đánh dấu không xoá" đã dùng xuyên suốt dự án), để trip["stops"]
        # khớp lại với thực tế là đơn này không thuộc tuyến nào.
        try:
            apply_stop_sequence(db, route_id, sequence)
        except Exception:
            legacy.mark_trip_stop(route["trip_id"], order["order_code"], "CANCELLED")
            raise
        audit.record(db, user["user_id"], "SIMULATION_APPLIED", "route", route_id,
                    f"add_order: thêm đơn {order['order_code']}")
    return get_route(db, route_id)
