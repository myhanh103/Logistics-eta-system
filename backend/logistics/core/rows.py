from typing import Any, Dict

from logistics.core.db import ExtDB
from logistics.core.errors import ExtError


def row_or_404(db: ExtDB, table: str, id_col: str, row_id: Any, message: str) -> Dict[str, Any]:
    row = db.one(f"SELECT * FROM {table} WHERE {id_col} = ?", (row_id,))
    if not row:
        raise ExtError(404, message)
    return row
