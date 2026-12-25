import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Optional

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPOSITORY_DIR = BACKEND_DIR.parent
STATE_DIR = BACKEND_DIR / "data"
DATASET_DIR = REPOSITORY_DIR / "data"
FRONTEND_DIST = REPOSITORY_DIR / "frontend" / "dist"
FORMER_DATABASE = BACKEND_DIR / "logistics_ext" / "core" / "data" / "logistics_ext.db"


def _accounts(path: Path) -> int:
    if not path.is_file():
        return -1
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as connection:
            return connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    except sqlite3.Error:
        return 0


def _databases() -> list[Path]:
    return sorted((STATE_DIR / "logistics_ext.db", FORMER_DATABASE), key=_accounts, reverse=True)


def database_path() -> Path:
    return _databases()[0]


def unused_database() -> Optional[Path]:
    other = _databases()[1]
    return other if other.is_file() else None
