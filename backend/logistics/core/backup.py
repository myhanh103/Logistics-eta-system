from __future__ import annotations

import logging
import re
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from logistics.core.db import ExtDB

logger = logging.getLogger("logistics")

KEEP = 20
MIN_INTERVAL = timedelta(hours=1)
_FMT = "%Y-%m-%d_%H%M%S"
_NAME = re.compile(r"\d{4}-\d{2}-\d{2}_\d{6}")


def _backups(folder: Path) -> List[Path]:
    return sorted(p for p in folder.iterdir() if p.is_dir() and _NAME.fullmatch(p.name)) if folder.is_dir() else []


def _has_data(db: ExtDB, demo_usernames) -> bool:
    marks = ",".join("?" * len(demo_usernames))
    return bool(db.one("SELECT 1 FROM orders LIMIT 1") or db.one("SELECT 1 FROM vehicles LIMIT 1")
                or db.one(f"SELECT 1 FROM users WHERE username NOT IN ({marks}) LIMIT 1", demo_usernames))


def backup_on_start(db: ExtDB, folder: Path, files: Dict[str, str], demo_usernames, now: Optional[datetime] = None) -> Optional[Path]:
    if db.path == ":memory:":
        return None
    old = _backups(folder)
    if not _has_data(db, tuple(demo_usernames)):
        if old:
            targets = "; ".join(f"{name} -> {Path(path).resolve()}" for name, path in files.items())
            logger.warning("CSDL này chưa có dữ liệu nhưng có bản sao lưu ở %s. Muốn lấy lại: tắt hệ thống, chép đè: %s",
                           old[-1], targets)
        return None
    now = now or datetime.now()
    if old and timedelta(0) <= now - datetime.strptime(old[-1].name, _FMT) < MIN_INTERVAL:
        return None
    target, tmp = folder / now.strftime(_FMT), folder / "dang-ghi"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for name, path in files.items():
        if Path(path).is_file():
            with closing(sqlite3.connect(path)) as src, closing(sqlite3.connect(tmp / name)) as dst:
                src.backup(dst)
    tmp.rename(target)
    for p in _backups(folder)[:-KEEP]:
        shutil.rmtree(p, ignore_errors=True)
    logger.info("Đã sao lưu CSDL vào %s", target)
    return target
