from datetime import timedelta
from typing import Any, Dict, List, Optional

from logistics.features.tracking import eta_gateway as legacy
from logistics.core.db import ExtDB, now_iso
from logistics.features.notifications.notifications import notify as send
from logistics.features.notifications.notifications import notify_staff, order_code, order_customer_user


def list_alerts(db: ExtDB, only_open: bool) -> List[Dict[str, Any]]:
    sql = ("SELECT a.*, o.order_code FROM delay_alerts a JOIN orders o ON o.order_id = a.order_id")
    if only_open:
        sql += " WHERE a.status = 'OPEN'"
    return db.all(sql + " ORDER BY a.alert_id DESC")


def resolve_alerts(db: ExtDB, order_id: int) -> None:
    db.execute("UPDATE delay_alerts SET status = 'RESOLVED', resolved_at = ? WHERE order_id = ? AND status = 'OPEN'",
               (now_iso(), order_id))


def update_alert(db: ExtDB, route_id: int, order: Dict[str, Any], eta_min: float, ts: str, level: str,
                 defer: Optional[List[Dict[str, Any]]] = None) -> None:
    open_alert = db.one("SELECT alert_id, level FROM delay_alerts WHERE order_id = ? AND status = 'OPEN'", (order["order_id"],))
    if level == "on_time":
        if open_alert:
            resolve_alerts(db, order["order_id"])
        return
    slack = None
    if order["deadline"]:
        slack = round((legacy.parse_timestamp(order["deadline"]) - (legacy.parse_timestamp(ts) + timedelta(minutes=eta_min)))
                      .total_seconds() / 60.0, 1)
    if open_alert and open_alert["level"] == level:
        db.execute("UPDATE delay_alerts SET eta_min = ?, slack_min = ? WHERE alert_id = ?", (eta_min, slack, open_alert["alert_id"]))
        return
    seen = {r["level"] for r in db.all("SELECT level FROM delay_alerts WHERE order_id = ? AND route_id = ?",
                                       (order["order_id"], route_id))}
    notify = not seen or (level == "late" and "late" not in seen)
    if open_alert:
        resolve_alerts(db, order["order_id"])
    db.execute("INSERT INTO delay_alerts(route_id, order_id, level, eta_min, slack_min, deadline, created_at) VALUES (?,?,?,?,?,?,?)",
               (route_id, order["order_id"], level, eta_min, slack, order["deadline"], now_iso()))
    if not notify:
        return
    if level == "late":
        send(db, order_customer_user(db, order["order_id"]), "LATE_NOTICE", "Đơn có thể tới muộn",
             f"Đơn {order_code(db, order['order_id'])} dự kiến tới muộn hơn hẹn, còn khoảng {eta_min:.0f} phút.", order["order_id"])
    item = {"order_id": order["order_id"], "level": level, "eta_min": eta_min}
    if defer is not None:
        defer.append(item)
    else:
        send_alert_notifications(db, [item])


def send_alert_notifications(db: ExtDB, items: List[Dict[str, Any]]) -> None:
    if not items:
        return
    if len(items) == 1:
        it = items[0]
        code = order_code(db, it["order_id"])
        msg = (f"Đơn {code} đã trễ hạn (ETA {it['eta_min']} phút)." if it["level"] == "late"
               else f"Đơn {code} có nguy cơ trễ hạn (ETA {it['eta_min']} phút).")
        notify_staff(db, "DELAY_ALERT", "Cảnh báo giao trễ", msg, it["order_id"])
        return
    lines = ", ".join(f"{order_code(db, it['order_id'])} ({'trễ' if it['level'] == 'late' else 'nguy cơ trễ'})" for it in items)
    notify_staff(db, "DELAY_ALERT", "Cảnh báo giao trễ", f"{len(items)} đơn phía sau có nguy cơ trễ hạn: {lines}.")
