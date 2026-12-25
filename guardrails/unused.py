import sys
from pathlib import Path

from vulture import Vulture

ROOT = Path(__file__).resolve().parents[1]
REPORTED = {"function", "class", "method", "property", "import", "unreachable_code"}
FRAMEWORK_DECORATORS = ["@router.*", "@app.*", "@field_validator", "@model_validator", "@root_validator"]
ENTRY_POINTS = {"reset_db", "wait_until_empty"}


def unused_items():
    scanner = Vulture(ignore_decorators=FRAMEWORK_DECORATORS)
    scanner.scavenge([str(ROOT / "backend" / "logistics")], exclude=["*/tests/*"])
    return [item for item in scanner.get_unused_code(min_confidence=60) if item.typ in REPORTED and item.name not in ENTRY_POINTS]


if __name__ == "__main__":
    found = unused_items()
    for item in found:
        print(f"{Path(item.filename).relative_to(ROOT)}:{item.first_lineno}: {item.typ} {item.name} không còn được dùng")
    sys.exit(1 if found else 0)
