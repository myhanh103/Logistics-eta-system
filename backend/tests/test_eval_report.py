"""
Kiểm tra phần báo cáo đánh giá: MAE theo khung giờ và script xuất bảng/biểu đồ.
Không train lại model; dùng metrics giả ghi vào thư mục tạm.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load(name, rel_path):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


train = _load("train_route_eta_model_for_test", "eta_model/training/train_route_eta_model.py")
export = _load("export_report_for_test", "scripts/export_report.py")


def test_every_hour_has_exactly_one_time_slot():
    for hour in range(24):
        matches = [code for code, _, hours in train.TIME_SLOTS if hour in hours]
        assert len(matches) == 1, hour
        assert train.time_slot_of(hour) == matches[0]
    assert train.time_slot_of(8) == "cao_diem_sang"
    assert train.time_slot_of(17) == "cao_diem_chieu"


def test_vn_number_format():
    assert export.vn(1.346) == "1,35"
    assert export.vn(78.52, 1) == "78,5"
    assert export.vn(None) == "-"


def _model_result(mae):
    return {key: {"mae_min": mae + i, "within_10min_pct": 90.0 - i, "n": 10}
            for i, (key, _) in enumerate(export.MODELS)}


def _fake_metrics():
    return {
        "version": "test", "trained_at": "2026-12-01", "rows": 30,
        "rows_by_source": {"map_estimate": 30},
        "metrics": {
            "time_split": {
                "overall": _model_result(1.0),
                "by_source": {"map_estimate": _model_result(1.0)},
                "by_time_slot": {"cao_diem_chieu": {"label": "Cao điểm chiều (15-19h)", **_model_result(2.0)}},
            },
            "leave_one_route_out": {"R1": _model_result(3.0)},
        },
    }


def test_export_report_writes_tables(tmp_path, monkeypatch):
    metrics_file = tmp_path / "metrics.json"
    metrics_file.write_text(json.dumps(_fake_metrics()), encoding="utf-8")
    monkeypatch.setattr(export, "METRICS_FILE", metrics_file)
    monkeypatch.setattr(export, "BENCHMARK_DIR", tmp_path / "no_benchmark")
    monkeypatch.setattr(export, "OUT_DIR", tmp_path / "report")
    monkeypatch.setattr(export, "REPO_ROOT", tmp_path)

    export.main()

    out = tmp_path / "report"
    md = (out / "bang_so_sanh.md").read_text(encoding="utf-8")
    assert "Bảng 1." in md and "Bảng 3." in md and "Cao điểm chiều" in md
    assert (out / "bang1_tong_quan.csv").exists()
    assert (out / "bang4_tuyen_chua_thay.csv").exists()
    assert not (out / "bang5_phan_hoi_api.csv").exists()   # chưa đo benchmark
    if importlib.util.find_spec("matplotlib"):
        assert (out / "hinh1_mae.png").stat().st_size > 1000
        assert (out / "hinh3_khung_gio.png").exists()


def test_export_report_without_metrics_exits(tmp_path, monkeypatch):
    monkeypatch.setattr(export, "METRICS_FILE", tmp_path / "missing.json")
    monkeypatch.setattr(export, "REPO_ROOT", tmp_path)
    with pytest.raises(SystemExit):
        export.main()
