"""scripts/compare_sources.py: so sánh nguồn nhãn theo tuyến và khung giờ (dữ liệu giả, thư mục tạm)."""

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("compare_sources_for_test", REPO_ROOT / "scripts/compare_sources.py")
cs = importlib.util.module_from_spec(spec)
sys.modules["compare_sources_for_test"] = cs
spec.loader.exec_module(cs)


def _write(path, label, minutes_by_hour, km, weekend_minutes=None):
    rows = []
    for hour, minutes in minutes_by_hour.items():
        rows.append({"route_id": "R1", "hour": hour, "day_of_week": 1, "actual_travel_time": minutes,
                     "distance_km": km, "label_type": label, "date": "2026-12-08"})
        if weekend_minutes is not None:
            rows.append({"route_id": "R1", "hour": hour, "day_of_week": 6, "actual_travel_time": weekend_minutes,
                         "distance_km": km, "label_type": label, "date": "2026-12-12"})
    pd.DataFrame(rows).to_csv(path, index=False)


@pytest.fixture
def sources(tmp_path, monkeypatch):
    hist, fc, live = tmp_path / "hist.csv", tmp_path / "fc.csv", tmp_path / "live.csv"
    _write(hist, "map_estimate", {8: 30, 17: 40}, 5.3, weekend_minutes=20)
    _write(fc, "map_api_forecast", {8: 9, 17: 10, 22: 8}, 3.5)
    _write(live, "map_api_live", {8: 10, 17: 20}, 3.5)
    srcs = [("map_estimate", "Ước tính", hist, "#257de0"),
            ("map_api_forecast", "Dự báo", fc, "#f47230"),
            ("map_api_live", "Trực tiếp", live, "#00b894"),
            ("measured", "Đo thật", tmp_path / "none.csv", "#191919")]
    monkeypatch.setattr(cs, "SOURCES", srcs)
    monkeypatch.setattr(cs, "OSRM_REF_FILE", tmp_path / "no_osrm.csv")
    return srcs


def test_reference_prefers_live_and_ratios_per_slot(sources):
    df = cs.load_sources(sources)
    assert cs.reference_source(df) == "map_api_live"
    table = cs.by_slot(df, "map_api_live").set_index(["slot", "source"])
    # Cao điểm sáng: ước tính (30 thứ Ba + 20 thứ Bảy) / 2 = 25 so với 10 -> 2,5
    assert table.loc[("Cao điểm sáng (7-9h)", "map_estimate"), "ratio_vs_ref"] == pytest.approx(2.5)
    assert table.loc[("Cao điểm chiều (15-19h)", "map_api_forecast"), "ratio_vs_ref"] == pytest.approx(0.5)
    # Khung giờ trực tiếp chưa có (22h) -> không có tỉ lệ
    assert pd.isna(table.loc[("Tối (20-23h)", "map_api_forecast"), "ratio_vs_ref"])


def test_weekdays_only_drops_weekend(sources):
    df = cs.load_sources(sources, weekdays_only=True)
    assert set(df[df["source"] == "map_estimate"]["minutes"]) == {30, 40}


def test_measured_becomes_reference_when_present(sources, tmp_path):
    _write(sources[3][2], "measured", {8: 12}, 3.6)
    assert cs.reference_source(cs.load_sources(sources)) == "measured"


def test_main_writes_report(sources, tmp_path, monkeypatch):
    out = tmp_path / "report"
    monkeypatch.setattr(sys, "argv", ["compare_sources.py", "--out-dir", str(out)])
    cs.main()
    md = (out / "so_sanh_nguon.md").read_text(encoding="utf-8")
    assert "Bảng 1." in md and "Bảng 2." in md and "Trực tiếp" in md
    assert (out / "so_sanh_nguon_khung.csv").exists() and (out / "so_sanh_nguon_gio.csv").exists()
    if importlib.util.find_spec("matplotlib"):
        assert (out / "hinh6_so_sanh_nguon.png").stat().st_size > 1000


def test_main_needs_two_sources(sources, monkeypatch, tmp_path):
    monkeypatch.setattr(cs, "SOURCES", sources[:1])
    monkeypatch.setattr(sys, "argv", ["compare_sources.py", "--out-dir", str(tmp_path / "r")])
    with pytest.raises(SystemExit):
        cs.main()
