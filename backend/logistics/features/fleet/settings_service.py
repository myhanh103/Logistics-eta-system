from __future__ import annotations

from typing import Any, Dict, List, Optional

from logistics.core.db import ExtDB, now_iso
from logistics.core.errors import ExtError
from logistics.features.audit_log import audit_service as audit
from logistics.features.places import geo_quality
from logistics.core.rows import row_or_404


def list_depots(db: ExtDB) -> List[Dict[str, Any]]:
    rows = db.all("SELECT * FROM depots ORDER BY depot_id")
    return [{**d, "commune": geo_quality.check_delivery_point(d["lat"], d["lng"]).commune} for d in rows]


def create_depot(db: ExtDB, *, name: str, lat: float, lng: float, actor: Optional[int] = None) -> Dict[str, Any]:
    name = name.strip()
    if not name:
        raise ExtError(422, "Tên kho không được để trống")
    place = geo_quality.check_delivery_point(lat, lng)
    if not place.ok:
        raise ExtError(422, place.message)
    with db.tx():
        if db.one("SELECT 1 FROM depots WHERE name = ?", (name,)):
            raise ExtError(409, "Đã có kho tên này")
        depot_id = db.execute("INSERT INTO depots(name, lat, lng, created_at) VALUES (?,?,?,?)", (name, lat, lng, now_iso())).lastrowid
        audit.record(db, actor, "DEPOT_CREATED", "depot", depot_id, name)
    return row_or_404(db, "depots", "depot_id", depot_id, "Không tìm thấy kho")


def delete_depot(db: ExtDB, depot_id: int, actor: Optional[int] = None) -> None:
    row = row_or_404(db, "depots", "depot_id", depot_id, "Không tìm thấy kho")
    with db.tx():
        db.execute("DELETE FROM depots WHERE depot_id = ?", (depot_id,))
        audit.record(db, actor, "DEPOT_DELETED", "depot", depot_id, row["name"])


def cost_rates(db: ExtDB) -> Dict[str, Dict[str, float]]:
    return {r["vehicle_type"]: {"per_km": r["per_km"], "per_hour": r["per_hour"]} for r in db.all("SELECT * FROM cost_rates")}


def set_cost_rate(db: ExtDB, *, vehicle_type: str, per_km: float, per_hour: float,
                  actor: Optional[int] = None) -> Dict[str, Dict[str, float]]:
    with db.tx():
        db.execute("INSERT INTO cost_rates(vehicle_type, per_km, per_hour, updated_at) VALUES (?,?,?,?) ON CONFLICT(vehicle_type) "
                   "DO UPDATE SET per_km = excluded.per_km, per_hour = excluded.per_hour, updated_at = excluded.updated_at",
                   (vehicle_type, per_km, per_hour, now_iso()))
        audit.record(db, actor, "COST_RATE_SET", "cost_rate", None, f"{vehicle_type}: {per_km:g} đ/km, {per_hour:g} đ/giờ")
    return cost_rates(db)
