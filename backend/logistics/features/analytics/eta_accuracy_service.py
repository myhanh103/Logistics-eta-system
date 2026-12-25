from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List, Optional

from logistics.features.tracking import eta_gateway as legacy
from logistics.core.db import ExtDB

NO_DATA_MESSAGE = "Chưa có chuyến giao thật được xác nhận"
NO_ETA_MESSAGE = "Có điểm đã giao nhưng chưa có bản ghi ETA nào trước giờ giao để so sánh"
NO_DEADLINE_MESSAGE = "Có điểm đã giao nhưng không đơn nào có hạn giao để đánh giá cảnh báo"
NOTES = [
    "Sai số ETA đo theo giờ TỚI điểm: route_stops.arrived_at (GPS ghi nhận vào bán kính điểm); điểm không có "
    "arrived_at thì dùng completed_at (lúc bấm 'Đã giao', gồm thời gian giao -> sai số lệch dương). Cột eta_reference "
    "cho biết mốc đã dùng.",
    "arrived_at và eta_logs.recorded_at là giờ đồng hồ thiết bị (timestamp GPS); completed_at là giờ đồng hồ máy chủ. "
    "Đồng hồ điện thoại lệch thì sai số ETA lệch theo, nhất là ở các điểm phải dùng completed_at.",
    "Trễ hạn thật (actually_late, đánh giá cảnh báo) xét completed_at so với deadline.",
]


def _ts(value: str):
    return legacy.parse_timestamp(value)


def _err_min(actual, predicted) -> Optional[float]:
    return None if predicted is None else round((actual - predicted).total_seconds() / 60.0, 2)


def _eta_summary(errors: List[float]) -> Dict[str, Optional[float]]:
    if not errors:
        return {"mae_min": None, "within_5_min": None, "within_10_min": None}
    n = len(errors)
    return {"mae_min": round(sum(abs(e) for e in errors) / n, 2),
            "within_5_min": round(sum(abs(e) <= 5 for e in errors) / n, 4),
            "within_10_min": round(sum(abs(e) <= 10 for e in errors) / n, 4)}


def eta_accuracy(db: ExtDB, route_id: Optional[int] = None, since: Optional[str] = None) -> Dict[str, Any]:
    where, params = "rs.status = 'COMPLETED' AND rs.completed_at IS NOT NULL", []
    if route_id is not None:
        where, params = where + " AND rs.route_id = ?", [route_id]
    if since is not None:
        where, params = where + " AND rs.completed_at >= ?", [*params, since]
    delivered = db.all(
        "SELECT rs.route_id, rs.order_id, rs.arrived_at, rs.completed_at, o.order_code, o.deadline FROM route_stops rs "
        f"JOIN orders o ON o.order_id = rs.order_id WHERE {where} ORDER BY rs.completed_at", params)
    stops, first_errs, last_errs = [], [], []
    tp = fp = fn = tn = 0
    has_deadline = False
    for d in delivered:
        actual = _ts(d["completed_at"])
        reference = "arrived_at" if d["arrived_at"] else "completed_at"
        arrival = _ts(d[reference])
        logs = sorted(((_ts(r["recorded_at"]), r["eta_min"]) for r in db.all(
            "SELECT recorded_at, eta_min FROM eta_logs WHERE route_id = ? AND order_id = ? ORDER BY eta_id",
            (d["route_id"], d["order_id"]))), key=lambda log: log[0])
        logs = [(t, m) for t, m in logs if (t < arrival if reference == "arrived_at" else t <= arrival)]
        first = logs[0][0] + timedelta(minutes=logs[0][1]) if logs else None
        last = logs[-1][0] + timedelta(minutes=logs[-1][1]) if logs else None
        first_err, last_err = _err_min(arrival, first), _err_min(arrival, last)
        if first_err is not None:
            first_errs.append(first_err)
            last_errs.append(last_err)
        row = {"route_id": d["route_id"], "order_code": d["order_code"], "deadline": d["deadline"],
               "arrived_at": d["arrived_at"], "completed_at": d["completed_at"], "eta_reference": reference,
               "first_predicted_at": first.isoformat() if first else None,
               "last_predicted_at": last.isoformat() if last else None,
               "first_error_min": first_err, "last_error_min": last_err,
               "alerted": None, "actually_late": None}
        if d["deadline"]:
            has_deadline = True
            alerts = [a for a in db.all(
                "SELECT level, created_at FROM delay_alerts WHERE route_id = ? AND order_id = ? ORDER BY created_at",
                (d["route_id"], d["order_id"])) if _ts(a["created_at"]) <= actual]
            late = actual > _ts(d["deadline"])
            row["alerted"] = alerts[-1]["level"] if alerts else None
            row["actually_late"] = late
            tp, fp, fn, tn = (tp + (bool(alerts) and late), fp + (bool(alerts) and not late),
                              fn + (not alerts and late), tn + (not alerts and not late))
        stops.append(row)
    return {
        "delivered_stops": len(delivered), "stops_with_eta": len(first_errs),
        "first_eta": _eta_summary(first_errs), "last_eta": _eta_summary(last_errs),
        "alerts": {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
                   "precision": round(tp / (tp + fp), 4) if tp + fp else None,
                   "recall": round(tp / (tp + fn), 4) if tp + fn else None},
        "stops": stops,
        "notes": NOTES,
        "message": None if delivered else NO_DATA_MESSAGE,
        "eta_message": None if first_errs else (NO_DATA_MESSAGE if not delivered else NO_ETA_MESSAGE),
        "alerts_message": None if has_deadline else (NO_DATA_MESSAGE if not delivered else NO_DEADLINE_MESSAGE),
    }
