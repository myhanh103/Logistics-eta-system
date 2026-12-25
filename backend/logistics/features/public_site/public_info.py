import os
from typing import Any, Dict

from logistics.features.tracking import eta_gateway as legacy
from logistics.core import config
from logistics.core.db import ExtDB

CONTACT_FIELDS = ("owner", "tax_code", "phone", "email", "hours")
SOCIAL_SITES = ("instagram", "facebook", "tiktok")


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _link(name: str) -> str:
    url = _env(name)
    return url if url.startswith("https://") else ""


def read(db: ExtDB) -> Dict[str, Any]:
    counts = db.one(
        "SELECT (SELECT count(*) FROM orders WHERE status = 'DELIVERED') AS delivered_orders,"
        " (SELECT count(*) FROM shippers s JOIN users u USING (user_id) WHERE u.is_active = 1) AS active_shippers"
    )
    return {
        "stats": {**counts, **legacy.eta_report_summary(), "answer_min": config.ANSWER_MIN},
        "contact": {field: _env(f"EXT_CONTACT_{field.upper()}") for field in CONTACT_FIELDS},
        "social": {site: _link(f"EXT_SOCIAL_{site.upper()}") for site in SOCIAL_SITES},
    }
