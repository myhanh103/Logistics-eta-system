from typing import Iterable, Optional

from logistics.core.db import ExtDB


def total_kg(db: ExtDB, order_ids: Iterable[int]) -> float:
    ids = tuple(order_ids)
    if not ids:
        return 0.0
    return db.one(f"SELECT COALESCE(SUM(weight_kg * quantity), 0) AS kg FROM order_details WHERE order_id IN ({','.join('?' * len(ids))})",
                  ids)["kg"]


def too_heavy_note(db: ExtDB, order_id: int) -> Optional[str]:
    fleet = db.one("SELECT MAX(capacity_kg) AS top, COUNT(*) AS n, COUNT(capacity_kg) AS known FROM vehicles WHERE status != 'INACTIVE'")
    kg = total_kg(db, [order_id])
    if not fleet["n"] or fleet["known"] < fleet["n"] or kg <= fleet["top"] + 1e-9:
        return None
    return (f"Hàng nặng {kg:g} kg, vượt sức chở của mọi xe hiện có (nhiều nhất {fleet['top']:g} kg) nên chưa gán được shipper. "
            "Bạn có thể hủy rồi chia thành các đơn nhẹ hơn, hoặc chờ quản lý sắp xếp xe.")
