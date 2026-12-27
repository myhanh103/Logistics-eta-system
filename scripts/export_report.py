"""
Xuất bảng và biểu đồ cho báo cáo từ kết quả đánh giá model.

Đầu vào:
  eta_model/models/route_eta_model.metrics.json   (tạo bởi eta_model/training/train_route_eta_model.py)
  docs/benchmark/benchmark_*.json          (tạo bởi scripts/benchmark_api.py, nếu có)

Đầu ra: docs/report/
  bang_so_sanh.md          tất cả bảng dạng Markdown (dán vào Word/Google Docs)
  *.csv                    từng bảng dạng CSV (mở bằng Excel)
  hinh1_mae.png            MAE của Baseline / RF cũ / RF mới so với mục tiêu
  hinh2_sai_duoi_10.png    tỷ lệ dự báo sai <= 10 phút so với mục tiêu
  hinh3_khung_gio.png      MAE theo khung giờ
  hinh4_tuyen_chua_thay.png  MAE khi gặp tuyến chưa từng thấy
  hinh5_phan_hoi_api.png   thời gian phản hồi API (nếu đã đo)

Cách dùng (từ thư mục gốc repo):
  pip install -r scripts/requirements-report.txt
  python scripts/export_report.py
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
METRICS_FILE = REPO_ROOT / "eta_model" / "models" / "route_eta_model.metrics.json"
BENCHMARK_DIR = REPO_ROOT / "docs" / "benchmark"
OUT_DIR = REPO_ROOT / "docs" / "report"

TARGET_MAE = 10      # mục tiêu đề tài: MAE <= 10 phút
TARGET_WITHIN = 70   # >= 70% dự báo sai <= 10 phút

MODELS = [
    ("baseline_route_mean", "Baseline (TB theo tuyến)"),
    ("rf_old_route_id", "RF cũ (theo route_id)"),
    ("rf_new_ratio", "RF mới (đang dùng)"),
]
# Bảng màu phân loại cố định (đã kiểm tra tách màu cho người mù màu); thứ tự không đổi
COLORS = ["#257de0", "#f47230", "#00b894"]
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e6e6e6"
SOURCE_LABEL = {
    "map_estimate": "Ước tính bản đồ",
    "map_api_forecast": "Dự báo TomTom",
    "map_api_live": "TomTom trực tiếp",
    "measured": "Đo thật",
}


def vn(value, digits=2) -> str:
    """Số kiểu Việt Nam: dấu phẩy thập phân."""
    if value is None:
        return "-"
    return f"{value:.{digits}f}".replace(".", ",")


# ---------------------------------------------------------------------------
# Bảng
# ---------------------------------------------------------------------------
def model_rows(groups: list[tuple[str, dict]], field: str = "mae_min", digits=2) -> list[list[str]]:
    rows = []
    for name, res in groups:
        rows.append([name] + [vn(res.get(key, {}).get(field), digits) for key, _ in MODELS]
                    + [str(res.get("rf_new_ratio", {}).get("n", "-"))])
    return rows


def write_table(md: list[str], csv_name: str, title: str, header: list[str], rows: list[list[str]], note=""):
    md.append(f"### {title}\n")
    md.append("| " + " | ".join(header) + " |")
    md.append("|" + "|".join(["---"] + ["---:"] * (len(header) - 1)) + "|")
    md += ["| " + " | ".join(r) + " |" for r in rows]
    if note:
        md.append(f"\n_{note}_")
    md.append("")
    with (OUT_DIR / csv_name).open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)


# ---------------------------------------------------------------------------
# Biểu đồ
# ---------------------------------------------------------------------------
def setup_matplotlib():
    try:
        import matplotlib
    except ImportError:
        print("[!] Chưa cài matplotlib, bỏ qua phần biểu đồ: pip install -r scripts/requirements-report.txt")
        return None
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "font.family": "DejaVu Sans",   # có đủ dấu tiếng Việt
        "font.size": 10,
        "axes.edgecolor": GRID, "axes.labelcolor": TEXT_2, "axes.titlecolor": TEXT,
        "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "xtick.color": TEXT_2, "ytick.color": TEXT_2,
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8,
        "axes.axisbelow": True, "legend.frameon": False, "figure.dpi": 100, "savefig.dpi": 200,
    })
    return plt


def bar_by_model(plt, results: dict, field: str, unit: str, title: str, target: float, target_label: str,
                 filename: str, ymax=None):
    labels = [label for _, label in MODELS]
    values = [results.get(key, {}).get(field) or 0 for key, _ in MODELS]
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    bars = ax.bar(labels, values, color=COLORS, width=0.55, edgecolor="white", linewidth=2)
    for bar, value in zip(bars, values):
        ax.annotate(f"{vn(value, 2 if unit == 'phút' else 1)} {unit}", (bar.get_x() + bar.get_width() / 2, value),
                    xytext=(0, 4), textcoords="offset points", ha="center", color=TEXT, fontsize=10)
    ax.axhline(target, color=TEXT, linewidth=1.2, linestyle=(0, (4, 3)))
    ax.annotate(target_label, (len(labels) - 0.6, target), xytext=(0, 4), textcoords="offset points",
                ha="right", color=TEXT_2, fontsize=9)
    ax.set_ylim(0, ymax or max(values + [target]) * 1.25)
    ax.set_ylabel(unit)
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(OUT_DIR / filename)
    plt.close(fig)


def grouped_by_model(plt, groups: list[tuple[str, dict]], title: str, filename: str, ylabel="MAE (phút)"):
    import numpy as np

    names = [n for n, _ in groups]
    x = np.arange(len(names))
    width = 0.26
    fig, ax = plt.subplots(figsize=(max(6.4, 1.3 * len(names) + 2), 4.0))
    for i, ((key, label), color) in enumerate(zip(MODELS, COLORS)):
        vals = [res.get(key, {}).get("mae_min") or 0 for _, res in groups]
        bars = ax.bar(x + (i - 1) * width, vals, width - 0.03, label=label, color=color,
                      edgecolor="white", linewidth=1)
        # Ghi số trên cột RF mới (model đang dùng); các cột khác đọc theo trục / bảng CSV
        if key == "rf_new_ratio":
            for bar, value in zip(bars, vals):
                ax.annotate(vn(value, 1), (bar.get_x() + bar.get_width() / 2, value), xytext=(0, 3),
                            textcoords="offset points", ha="center", fontsize=8, color=TEXT)
    ax.set_xticks(x, names)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend(loc="upper left", ncols=3, fontsize=8.5, bbox_to_anchor=(0, -0.13))
    fig.tight_layout()
    fig.savefig(OUT_DIR / filename, bbox_inches="tight")
    plt.close(fig)


def benchmark_chart(plt, results: dict, filename: str):
    import numpy as np

    names = list(results)
    p50 = [results[n].get("p50_ms") or 0 for n in names]
    p95 = [results[n].get("p95_ms") or 0 for n in names]
    y = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(7.2, 0.7 * len(names) + 1.4))
    ax.barh(y - 0.18, p50, 0.34, color=COLORS[0], label="p50 (trung vị)", edgecolor="white")
    ax.barh(y + 0.18, p95, 0.34, color=COLORS[1], label="p95", edgecolor="white")
    for yy, a, b in zip(y, p50, p95):
        ax.annotate(f"{vn(a, 0)} ms", (a, yy - 0.18), xytext=(4, 0), textcoords="offset points",
                    va="center", fontsize=8, color=TEXT)
        ax.annotate(f"{vn(b, 0)} ms", (b, yy + 0.18), xytext=(4, 0), textcoords="offset points",
                    va="center", fontsize=8, color=TEXT)
    ax.set_yticks(y, names)
    ax.invert_yaxis()
    ax.grid(axis="x", color=GRID)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("mili giây")
    ax.set_title("Thời gian phản hồi API")
    ax.set_xlim(0, max(p95 + [1]) * 1.25)
    ax.legend(loc="lower right", fontsize=8.5)
    fig.tight_layout()
    fig.savefig(OUT_DIR / filename)
    plt.close(fig)


# ---------------------------------------------------------------------------
def main() -> None:
    if not METRICS_FILE.exists():
        sys.exit(f"[LỖI] Chưa có {METRICS_FILE.relative_to(REPO_ROOT)}. "
                 f"Chạy trước: python ml/training/train_route_eta_model.py")
    report = json.loads(METRICS_FILE.read_text(encoding="utf-8"))
    metrics = report["metrics"]
    split = metrics["time_split"]
    overall = split["overall"]
    benchmarks = sorted(BENCHMARK_DIR.glob("benchmark_*.json"))
    bench = json.loads(benchmarks[-1].read_text(encoding="utf-8")) if benchmarks else None

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    header = ["", *[label for _, label in MODELS], "Số chuyến"]
    md = [
        "# Kết quả đánh giá model ETA\n",
        f"Model `{report.get('version')}`, train lúc {report.get('trained_at')}, "
        f"{report.get('rows')} chuyến: "
        + ", ".join(f"{SOURCE_LABEL.get(k, k)} {v}" for k, v in report.get("rows_by_source", {}).items())
        + ".\n",
        f"Mục tiêu đề tài: MAE ≤ {TARGET_MAE} phút và ≥ {TARGET_WITHIN}% dự báo sai lệch ≤ 10 phút.\n",
    ]
    if report.get("note"):
        md.append(f"> {report['note']}\n")

    write_table(md, "bang1_tong_quan.csv", "Bảng 1. So sánh trên tập test (chia theo thời gian)",
                ["Chỉ số", *[label for _, label in MODELS]],
                [["MAE (phút)", *[vn(overall[k]["mae_min"]) for k, _ in MODELS]],
                 ["Sai ≤ 10 phút (%)", *[vn(overall[k]["within_10min_pct"], 1) for k, _ in MODELS]],
                 ["Số chuyến test", *[str(overall[k]["n"]) for k, _ in MODELS]]],
                "Tập test: 20% chuyến cuối cùng theo thời gian của từng nguồn; dữ liệu TomTom chỉ dùng để train.")

    if split.get("by_source"):
        write_table(md, "bang2_theo_nguon.csv", "Bảng 2. MAE (phút) theo nguồn dữ liệu", header,
                    model_rows([(SOURCE_LABEL.get(k, k), v) for k, v in split["by_source"].items()]))
    if split.get("by_time_slot"):
        write_table(md, "bang3_khung_gio.csv", "Bảng 3. MAE (phút) theo khung giờ", header,
                    model_rows([(v["label"], v) for v in split["by_time_slot"].values()]))
    if metrics.get("leave_one_route_out"):
        write_table(md, "bang4_tuyen_chua_thay.csv",
                    "Bảng 4. MAE (phút) khi gặp tuyến chưa từng thấy", header,
                    model_rows([(f"Tuyến {k}", v) for k, v in metrics["leave_one_route_out"].items()]),
                    "Mỗi dòng: bỏ tuyến đó khỏi dữ liệu train rồi dự báo tuyến đó.")
    if bench:
        write_table(md, "bang5_phan_hoi_api.csv", "Bảng 5. Thời gian phản hồi API (mili giây)",
                    ["API", "Thành công", "Trung bình", "p50", "p95", "Lớn nhất"],
                    [[name, f"{r.get('ok')}/{r.get('n')}", vn(r.get("mean_ms"), 0), vn(r.get("p50_ms"), 0),
                      vn(r.get("p95_ms"), 0), vn(r.get("max_ms"), 0)] for name, r in bench["results"].items()],
                    f"Đo lúc {bench.get('measured_at')}, {bench.get('requests_per_api')} lần mỗi API, "
                    f"máy chủ {bench.get('base_url')}.")

    plt = setup_matplotlib()
    figures = []
    if plt:
        bar_by_model(plt, overall, "mae_min", "phút", "Sai số trung bình (MAE) trên tập test",
                     TARGET_MAE, f"Mục tiêu ≤ {TARGET_MAE} phút", "hinh1_mae.png")
        bar_by_model(plt, overall, "within_10min_pct", "%", "Tỷ lệ dự báo sai lệch ≤ 10 phút",
                     TARGET_WITHIN, f"Mục tiêu ≥ {TARGET_WITHIN}%", "hinh2_sai_duoi_10.png", ymax=110)
        figures += ["hinh1_mae.png", "hinh2_sai_duoi_10.png"]
        if split.get("by_time_slot"):
            grouped_by_model(plt, [(v["label"].split(" (")[0], v) for v in split["by_time_slot"].values()],
                             "MAE theo khung giờ (tập test)", "hinh3_khung_gio.png")
            figures.append("hinh3_khung_gio.png")
        if metrics.get("leave_one_route_out"):
            grouped_by_model(plt, [(f"Tuyến {k}", v) for k, v in metrics["leave_one_route_out"].items()],
                             "MAE khi gặp tuyến chưa từng thấy", "hinh4_tuyen_chua_thay.png")
            figures.append("hinh4_tuyen_chua_thay.png")
        if bench:
            benchmark_chart(plt, bench["results"], "hinh5_phan_hoi_api.png")
            figures.append("hinh5_phan_hoi_api.png")
        md.append("### Hình\n")
        md += [f"![{f}]({f})" for f in figures]

    (OUT_DIR / "bang_so_sanh.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Đã xuất vào {OUT_DIR.relative_to(REPO_ROOT)}/:")
    for path in sorted(OUT_DIR.iterdir()):
        print(f"  {path.name}")


if __name__ == "__main__":
    main()
