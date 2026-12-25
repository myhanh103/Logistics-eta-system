import os
from pathlib import Path

from logistics.core.paths import BACKEND_DIR, STATE_DIR

DEFAULT_PATH = STATE_DIR / "risk_model.joblib"
FORMER_PATH = BACKEND_DIR / "logistics_ext" / "data" / "risk_model.joblib"


def enabled() -> bool:
    return os.environ.get("EXT_RISK_MODEL", "0") == "1"


def model_path() -> Path:
    default = DEFAULT_PATH if DEFAULT_PATH.is_file() or not FORMER_PATH.is_file() else FORMER_PATH
    return Path(os.environ.get("EXT_RISK_MODEL_PATH", str(default)))
