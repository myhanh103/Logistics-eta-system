from __future__ import annotations

from typing import Optional

from logistics.core.db import ExtDB, now_iso


def get_existing(db: ExtDB, scope: str, key: str, user_id: int) -> Optional[int]:
    row = db.one(
        "SELECT resource_id FROM idempotency_keys WHERE scope = ? AND key = ? AND user_id = ?",
        (scope, key, user_id),
    )
    return row["resource_id"] if row else None


def remember(db: ExtDB, scope: str, key: str, user_id: int, resource_id: Optional[int]) -> None:
    db.execute(
        "INSERT OR IGNORE INTO idempotency_keys(scope, key, user_id, resource_id, created_at) "
        "VALUES (?,?,?,?,?)",
        (scope, key, user_id, resource_id, now_iso()),
    )
