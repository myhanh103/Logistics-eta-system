from pathlib import Path

import pytest

from guardrails import architecture, check
from guardrails.comments import find_comments
from guardrails.documents import check_document


@pytest.mark.parametrize("name, text, lines", [
    ("a.py", 'x = "# không phải ghi chú"\n', []),
    ("a.py", "x = 1  # ghi chú\n", [1]),
    ("a.py", "import os  # noqa: F401\n", []),
    ("a.py", 'def f():\n    """mô tả"""\n    return 1\n', [2]),
    ("a.js", 'const u = "https://a.vn"; const r = /\\/\\/x/; const t = `//${u}//`;\n', []),
    ("a.js", "const t = `${a ? `//${b}` : 1}`; // ghi chú\n", [1]),
    ("a.js", "f(1);\n/* khối\n ghi chú */\ng();\n", [2]),
    ("a.css", "a { color: red; }\n/* x */\n", [2]),
    ("a.html", "<p>1</p>\n<!-- x -->\n", [2]),
    ("a.yml", "name: a\n# x\nrun: echo '#1'\n", [2]),
    ("a.sh", "#!/bin/sh\necho \"a # b\"\n", []),
    ("app.Dockerfile", "FROM a\n# x\n", [2]),
    ("a.py", "x = 1  # noqa giải thích dài\n#! mẹo\ny = 2  # type: chú thích\n", [1, 2, 3]),
    ("a.py", "#!/usr/bin/env python\nx = 1  # type: ignore[attr-defined]\n", []),
    ("a.py", "try:\n    f()\nfinally:\n    'mô tả'\nif a:\n    b()\nelse:\n    f'{x} mô tả'\n", [4, 8]),
    ("a.js", "// eslint-plugin giải thích\n/* eslint-disable no-unused-vars */\n", [1]),
    ("a.css", "a { content: \"/*\"; }\n", []),
    ("a.lua", "x = \"--profile\"\n-- y\n", [2]),
    ("a.html", "<script>\nf(); // x\n</script>\n<style>\n/* y */\n</style>\n", [2, 5]),
    ("a.ps1", "$a = 1\n<#\nx\n#>\n", [2]),
    ("a.sh", "echo a #ghi chú\ncat <<'EOF'\n# nội dung tệp\nEOF\n[ $# -gt 0 ]\n", [1]),
])
def test_comment_detection(tmp_path, name, text, lines):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    assert find_comments(path) == lines


@pytest.mark.parametrize("line, blocked", [
    ("Hệ thống dùng rừng ngẫu nhiên.", False),
    ("Gọi `GET /api/v1/trips` để lấy danh sách.", False),
    ("Nội dung do ChatGPT soạn.", True),
    ("Đợt nâng cấp V3 thay đổi kho dữ liệu.", True),
    ("Xem commit gần nhất.", True),
    ("Email và Hanoi không bị chặn; MAE là 1,67.", False),
    ("Không ai ngoài quản lý được duyệt; tuyến vành đai 2.", False),
    ("Dùng TLS v1.2; giao dịch được commit trước khi gửi.", False),
    ("Nội dung do AI viết.", True),
])
def test_document_rules(tmp_path, line, blocked):
    path = tmp_path / "a.md"
    path.write_text(line + "\n", encoding="utf-8")
    assert bool(check_document(path)) is blocked


def test_layer_and_dependency_violations_are_reported(tmp_path):
    base = tmp_path / "backend/logistics"
    for folder in ("core", "features/orders", "features/fleet"):
        (base / folder).mkdir(parents=True)
    (tmp_path / "frontend/src/shared").mkdir(parents=True)
    (base / "core/a.py").write_text("from logistics.features.orders import service\n")
    (base / "features/orders/service.py").write_text("from logistics.features.fleet import api\nfrom . import x\n")
    problems = "\n".join(architecture.check_layers(tmp_path))
    assert "tầng core" in problems and "lớp API của tính năng fleet" in problems and "dạng tương đối" in problems
    assert architecture.backend_dependencies(tmp_path) == {"orders": ["fleet"]}
    assert any("chưa khai báo" in p or "không còn phụ thuộc" in p for p in architecture.check_declared_dependencies(tmp_path))


def test_dynamic_and_relative_imports_cannot_hide_a_dependency(tmp_path):
    orders = tmp_path / "backend/logistics/features/orders"
    page = tmp_path / "frontend/src/features/orders/Page.jsx"
    orders.mkdir(parents=True)
    page.parent.mkdir(parents=True)
    (tmp_path / "frontend/src/shared").mkdir()
    (orders / "service.py").write_text("import importlib\nimportlib.import_module('logistics.features.fleet.zones')\nimportlib.import_module(name)\n")
    page.write_text('import X from "../fleet/X";\n')
    assert architecture.backend_dependencies(tmp_path) == {"orders": ["fleet"]}
    assert architecture.frontend_dependencies(tmp_path) == {"orders": ["fleet"]}
    assert any("lúc chạy" in p for p in architecture.check_layers(tmp_path))


def test_structure_and_powershell_encoding(tmp_path, monkeypatch):
    monkeypatch.setattr(check, "ROOT", tmp_path)
    (tmp_path / "a.ps1").write_text("Write-Host 'xin chào'\n", encoding="utf-8")
    (tmp_path / "b.ps1").write_text("Write-Host 'xin chào'\n", encoding="utf-8-sig")
    problems = check.structure([Path("a.ps1"), Path("b.ps1"), Path("backend/goi_moi/x.py")])
    assert len(problems) == 2 and "BOM" in problems[0] and "backend/logistics" in problems[1]


def test_repeated_soft_rule_must_become_hard(tmp_path, monkeypatch):
    path = tmp_path / "registry.json"
    path.write_text('{"rules": [{"id": "X", "statement": "", "occurrences": 2, "enforcement": "soft", "check": null}]}')
    monkeypatch.setattr(check, "REGISTRY", path)
    assert "phải chuyển thành luật chặn" in check.registry({})[0]


def test_repository_passes_every_guardrail():
    assert {name: problems for name, problems in check.run().items() if problems} == {}
