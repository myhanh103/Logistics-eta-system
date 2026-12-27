"""Script đánh giá cảnh báo trễ chạy được trên dữ liệu mô phỏng và xuất báo cáo."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_eval_delay_warning_runs_offline(tmp_path):
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "eval_delay_warning.py"), "--offline", "--every", "300",
                           "--out", str(tmp_path)], capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stderr[-800:]
    report = (tmp_path / "danh_gia_canh_bao_tre.md").read_text(encoding="utf-8")
    for heading in ("## A. Sai số ETA", "## B. Cảnh báo với hạn giao thật", "## C. Độ nhạy"):
        assert heading in report
    assert "30 chuyến" in report and (tmp_path / "danh_gia_canh_bao_tre.csv").exists()
