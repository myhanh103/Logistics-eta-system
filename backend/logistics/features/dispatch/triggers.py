from typing import Callable

from logistics.core.db import ExtDB
from logistics.core.deps import guard
from logistics.features.dispatch.instant_service import retry_waiting


def guard_then_dispatch(fn: Callable, db: ExtDB, *args, **kwargs):
    result = guard(fn, db, *args, **kwargs)
    retry_waiting(db)
    return result
