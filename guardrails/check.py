import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from guardrails.architecture import check_declared_dependencies, check_layers  # noqa: E402
from guardrails.comments import find_comments  # noqa: E402
from guardrails.documents import check_document  # noqa: E402

TOP_LEVEL = {
    ".github", "audit", "backend", "data", "docker", "docs", "eta_model", "frontend", "gps_data", "guardrails", "osrm", "scripts",
}
BACKEND_FOLDERS = {"logistics", "tests", "data"}
BACKEND_PACKAGES = {"core", "features"}
FRONTEND_PACKAGES = {"app", "features", "shared", "test"}
REGISTRY = Path(__file__).with_name("registry.json")


def tracked_files():
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8")
    return [Path(name) for name in listed.split("\0") if name and (ROOT / name).is_file()]


def comments(files):
    return [f"{path}:{line}: có ghi chú trong mã" for path in files for line in find_comments(ROOT / path)]


def documents(files):
    return [f"{path}:{line}: tài liệu {reason}" for path in files if path.suffix == ".md" for line, reason in check_document(ROOT / path)]


def structure(files):
    problems = []
    for path in files:
        parts = path.parts
        if len(parts) > 1 and parts[0] not in TOP_LEVEL:
            problems.append(f"{path}: thư mục gốc {parts[0]} chưa được quy định")
        if parts[0] == "backend" and len(parts) > 2 and parts[1] not in BACKEND_FOLDERS:
            problems.append(f"{path}: mã máy chủ phải nằm trong backend/logistics")
        if path.suffix == ".ps1" and not (ROOT / path).read_bytes().startswith(b"\xef\xbb\xbf"):
            problems.append(f"{path}: tệp PowerShell có tiếng Việt phải lưu dạng UTF-8 có BOM")
        if parts[:2] == ("backend", "logistics") and len(parts) > 3 and parts[2] not in BACKEND_PACKAGES:
            problems.append(f"{path}: mã máy chủ phải nằm trong core hoặc features")
        if parts[:3] == ("backend", "logistics", "features") and len(parts) == 4 and parts[3] != "__init__.py":
            problems.append(f"{path}: mã tính năng phải nằm trong thư mục riêng của tính năng")
        if parts[:2] == ("frontend", "src") and len(parts) > 3 and parts[2] not in FRONTEND_PACKAGES:
            problems.append(f"{path}: mã giao diện phải nằm trong app, features hoặc shared")
    return problems


def registry(checks):
    problems = []
    for rule in json.loads(REGISTRY.read_text(encoding="utf-8"))["rules"]:
        if rule["occurrences"] >= 2 and rule["enforcement"] != "hard":
            problems.append(f"{rule['id']}: vi phạm lặp lại {rule['occurrences']} lần, phải chuyển thành luật chặn tự động")
        name = rule["check"]
        if rule["enforcement"] == "hard" and not (name in checks or str(name).startswith("external:")):
            problems.append(f"{rule['id']}: luật cứng chưa có phép kiểm tra tương ứng")
    return problems


def run():
    files = tracked_files()
    checks = {
        "comments": lambda: comments(files),
        "structure": lambda: structure(files),
        "layers": lambda: check_layers(ROOT),
        "dependencies": lambda: check_declared_dependencies(ROOT),
        "documents": lambda: documents(files),
    }
    checks["registry"] = lambda: registry(checks)
    return {name: check() for name, check in checks.items()}


if __name__ == "__main__":
    results = run()
    for name, problems in results.items():
        print(f"{'ĐẠT ' if not problems else 'CHẶN'} {name}: {len(problems)} vi phạm")
        for problem in problems:
            print(f"     {problem}")
    sys.exit(1 if any(results.values()) else 0)
