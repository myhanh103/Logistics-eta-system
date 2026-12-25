import os
import sys
from pathlib import Path

from logistics.core.paths import BACKEND_DIR, REPOSITORY_DIR


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if not os.environ.get(key.strip()):
            os.environ[key.strip()] = value.strip().strip('"').strip("'")


def prepare() -> None:
    if str(REPOSITORY_DIR) not in sys.path:
        sys.path.insert(0, str(REPOSITORY_DIR))
    load_env_file(BACKEND_DIR / ".env")
