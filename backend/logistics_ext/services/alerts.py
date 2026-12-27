"""Cảnh báo giao trễ: mở/đóng theo mức at_risk/late, không gửi thông báo lặp khi cùng mức."""

from datetime import timedelta
from typing import Any, Dict, List

from ..adapters import legacy_eta as legacy
from ..core.db import ExtDB, now_iso
from .notifications import notify_staff, order_code


def list_alerts(db: ExtDB, only_open: bool) -> List[Dict[str, Any]]:
    sql = ("SELECT a.*, o.order_code FROM delay_alerts a JOIN orders o ON o.order_id = a.order_id")
    if only_open:
        sql += " WHERE a.status = 'OPEN'"
    return db.all(sql + " ORDER BY a.alert_id DESC")


def resolve_alerts(db: ExtDB, order_id: int) -> None:
    db.execute("UPDATE delay_alerts SET status = 'RESOLVED', resolved_at = ? WHERE order_id = ? AND status = 'OPEN'",
               (now_iso(), order_id))


def update_alert(db: ExtDB, route_id: int, order: Dict[str, Any], resp, ts: str, level: str = None) -> None:
    level = level or resp.delay_risk
    open_alert = db.one("SELECT alert_id, level FROM delay_alerts WHERE order_id = ? AND status = 'OPEN'", (order["order_id"],))
    if level == "on_time":
        if open_alert:
            resolve_alerts(db, order["order_id"])
        return
    slack = None
    if order["deadline"]:
        slack = round((legacy.parse_timestamp(order["deadline"]) - (legacy.parse_timestamp(ts) + timedelta(minutes=resp.updated_eta_min)))
                      .total_seconds() / 60.0, 1)
    if open_alert and open_alert["level"] == level:  # cùng mức: chỉ cập nhật số liệu, không gửi thông báo lặp
        db.execute("UPDATE delay_alerts SET eta_min = ?, slack_min = ? WHERE alert_id = ?", (resp.updated_eta_min, slack, open_alert["alert_id"]))
        return
    if open_alert:  # đổi mức (at_risk <-> late): đóng cảnh báo cũ, mở cảnh báo mới
        resolve_alerts(db, order["order_id"])
    db.execute("INSERT INTO delay_alerts(route_id, order_id, level, eta_min, slack_min, deadline, created_at) VALUES (?,?,?,?,?,?,?)",
               (route_id, order["order_id"], level, resp.updated_eta_min, slack, order["deadline"], now_iso()))
    code = order_code(db, order["order_id"])
    msg = (f"Đơn {code} đã trễ hạn (ETA {resp.updated_eta_min} phút)." if level == "late"
           else f"Đơn {code} có nguy cơ trễ hạn (ETA {resp.updated_eta_min} phút).")
    notify_staff(db, "DELAY_ALERT", "Cảnh báo giao trễ", msg, order["order_id"])
