import ast
import json
import re
from pathlib import Path

DEPENDENCIES_FILE = Path(__file__).with_name("dependencies.json")
BACKEND = Path("backend/logistics")
FRONTEND = Path("frontend/src")
DYNAMIC = "<động>"
FRONTEND_IMPORT = re.compile(r"""(?:from|import)\s*\(?\s*["'](@/|\.\.?/)([^"']*)["']""")


def _backend_imports(path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.level:
            yield node.lineno, "."
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                yield node.lineno, f"{node.module}.{alias.name}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in ("import_module", "__import__"):
            first = node.args[0] if node.args else None
            yield node.lineno, first.value if isinstance(first, ast.Constant) else DYNAMIC


def _frontend_targets(root, path):
    source = (root / FRONTEND).resolve()
    for start, rest in FRONTEND_IMPORT.findall(path.read_text(encoding="utf-8")):
        target = (source / rest if start == "@/" else path.parent / start / rest).resolve()
        if target.is_relative_to(source):
            yield target.relative_to(source).parts


def _backend_edges(root):
    for path in sorted((root / BACKEND).rglob("*.py")):
        relative = path.relative_to(root / BACKEND)
        if "tests" in relative.parts:
            continue
        owner = relative.parts[1] if relative.parts[0] == "features" and len(relative.parts) > 2 else relative.parts[0]
        for line, target in _backend_imports(path):
            yield path.relative_to(root), line, owner, relative.parts[0], target


def backend_dependencies(root):
    found = {}
    for _, _, owner, layer, target in _backend_edges(root):
        parts = target.split(".")
        if layer == "features" and parts[:2] == ["logistics", "features"] and len(parts) > 2 and parts[2] != owner:
            found.setdefault(owner, set()).add(parts[2])
    return {name: sorted(targets) for name, targets in sorted(found.items())}


def frontend_dependencies(root):
    found = {}
    for path in sorted((root / FRONTEND / "features").rglob("*.js*")):
        owner = path.relative_to(root / FRONTEND / "features").parts[0]
        if "__tests__" in path.parts:
            continue
        for parts in _frontend_targets(root, path):
            if parts[0] == "features" and len(parts) > 1 and parts[1] != owner:
                found.setdefault(owner, set()).add(parts[1])
    return {name: sorted(targets) for name, targets in sorted(found.items())}


def check_layers(root):
    problems = []
    for path, line, owner, layer, target in _backend_edges(root):
        parts = target.split(".")
        if target == ".":
            problems.append(f"{path}:{line}: dùng đường dẫn nạp mã đầy đủ, không dùng dạng tương đối")
        elif target == DYNAMIC:
            problems.append(f"{path}:{line}: không nạp mã theo tên tính lúc chạy")
        elif layer == "core" and parts[:2] == ["logistics", "features"]:
            problems.append(f"{path}:{line}: tầng core không được phụ thuộc tính năng {parts[2]}")
        elif layer == "features" and parts[:2] == ["logistics", "features"] and len(parts) > 3:
            if parts[2] != owner and (parts[3] == "api" or parts[3].endswith("_api")) and owner != "tracking":
                problems.append(f"{path}:{line}: không nạp lớp API của tính năng {parts[2]}")
    for path in sorted((root / FRONTEND / "shared").rglob("*.js*")):
        for parts in _frontend_targets(root, path):
            if parts[0] == "features" and "__tests__" not in path.parts:
                problems.append(f"{path.relative_to(root)}: phần dùng chung không được phụ thuộc {'/'.join(parts[:2])}")
    return problems


def check_declared_dependencies(root):
    declared = json.loads(DEPENDENCIES_FILE.read_text(encoding="utf-8"))
    problems = []
    for side, actual in (("backend", backend_dependencies(root)), ("frontend", frontend_dependencies(root))):
        for owner in sorted(set(actual) | set(declared[side])):
            known, real = set(declared[side].get(owner, [])), set(actual.get(owner, []))
            for target in sorted(real - known):
                problems.append(f"{side}: {owner} phụ thuộc {target} nhưng chưa khai báo trong guardrails/dependencies.json")
            for target in sorted(known - real):
                problems.append(f"{side}: {owner} không còn phụ thuộc {target}, hãy gỡ khai báo")
    return problems
