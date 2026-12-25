import logging
import time
from typing import Any, Dict

from logistics.core.db import ExtDB
from logistics.features.notifications.notifications import notification_queue

logger = logging.getLogger("logistics")
_START_TIME = time.time()


def _check_database(db: ExtDB) -> Dict[str, Any]:
    try:
        db.one("SELECT 1")
        return {"ok": True}
    except Exception:  # noqa: BLE001
        logger.exception("Health check: CSDL lỗi")
        return {"ok": False, "error": "database_unavailable"}


def _check_risk_model() -> Dict[str, Any]:
    from logistics.features.tracking import risk_model

    if not risk_model.enabled():
        return {"enabled": False}
    bundle = risk_model.load()
    return {"enabled": True, "loaded": bundle is not None}


def check(db: ExtDB) -> Dict[str, Any]:
    checks = {
        "database": _check_database(db),
        "notification_queue": {"ok": True, "pending": notification_queue.size()},
        "risk_model": _check_risk_model(),
    }
    healthy = checks["database"]["ok"] and checks["notification_queue"]["ok"]
    return {
        "status": "ok" if healthy else "degraded",
        "uptime_seconds": round(time.time() - _START_TIME, 1),
        "checks": checks,
    }
