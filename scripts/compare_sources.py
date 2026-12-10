"""
So sánh các nguồn nhãn thời gian đi trên cùng tuyến và cùng giờ, để biết nguồn nào đáng tin.

Nguồn (file nào có thì dùng):
  data/trips_history.csv    map_estimate      ước tính nhập tay từ bản đồ
  data/tomtom_trips.csv     map_api_forecast  dự báo TomTom theo lịch sử giao thông
  data/tomtom_live.csv      map_api_live      TomTom giao thông trực tiếp (collect_tomtom.py --live)
  data/measured_trips.csv   measured          chuyến đo thật

Đầu ra: docs/report/
  so_sanh_nguon.md           các bảng dạng Markdown (dán vào báo cáo)
  so_sanh_nguon_gio.csv      thời gian trung bình theo tuyến x giờ x nguồn
  so_sanh_nguon_khung.csv    theo tuyến x khung giờ x nguồn, kèm tỉ lệ so với nguồn đối chiếu
  hinh6_so_sanh_nguon.png    mỗi tuyến một ô: thời gian đi theo giờ trong ngày của từng nguồn

Nguồn đối chiếu (mẫu số của tỉ lệ): measured nếu có, không thì TomTom trực tiếp, không thì
dự báo TomTom. Tỉ lệ 1,00 = khớp; 2,00 = nguồn đó dài gấp đôi nguồn đối chiếu.

Cách dùng (từ thư mục gốc repo):
  pip install -r scripts/requirements-report.txt
  python scripts/compare_sources.py
  python scripts/compare_sources.py --weekdays-only     # chỉ thứ Hai - thứ Sáu
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = REPO_ROOT / "docs" / "report"
OSRM_REF_FILE = REPO_ROOT / "data" / "raw" / "osrm_reference.csv"

# (nhãn, tên hiển thị, file, màu). Thứ tự cố định: màu đi theo nguồn, không theo số nguồn có mặt
SOURCES = [
    ("map_estimate", "Ước tính nhập tay", REPO_ROOT / "data" / "trips_history.csv", "#257de0"),
    ("map_api_forecast", "Dự báo TomTom", REPO_ROOT / "data" / "tomtom_trips.csv", "#f47230"),
    ("map_api_live", "TomTom trực tiếp", REPO_ROOT / "data" / "tomtom_live.csv", "#00b894"),
    ("measured", "Đo thật", REPO_ROOT / "data" / "measured_trips.csv", "#191919"),
]
REFERENCE_ORDER = ["measured", "map_api_live", "map_api_forecast"]
SLOTS = [
    ("Sáng sớm (6h)", range(6, 7)),
    ("Cao điểm sáng (7-9h)", range(7, 10)),
    ("Trưa (10-14h)", range(10, 15)),
    ("Cao điểm chiều (15-19h)", range(15, 20)),
    ("Tối (20-23h)", range(20, 24)),
    ("Đêm (0-5h)", range(0, 6)),
]
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e6e6e6"


def vn(value, digits=1) -> str:
    if value is None or pd.isna(value):
        return "-"
    return f"{value:.{digits}f}".replace(".", ",")


def slot_of(hour: int) -> str:
    return next(name for name, hours in SLOTS if hour in hours)


def load_sources(sources=None, weekdays_only=False) -> pd.DataFrame:
    frames = []
    for label, name, path, _ in (SOURCES if sources is None else sources):
        if not path.exists():
            continue
        df = pd.read_csv(path, encoding="utf-8-sig")
        need = {"route_id", "hour", "actual_travel_time"}
        if not need.issubset(df.columns):
            print(f"[!] Bỏ qua {path.name}: thiếu cột {sorted(need - set(df.columns))}")
            continue
        if "label_type" in df.columns:
            df = df[df["label_type"].fillna(label) == label]
        if weekdays_only and "day_of_week" in df.columns:
            df = df[df["day_of_week"] < 5]
        df = df.dropna(subset=["actual_travel_time"])
        frames.append(pd.DataFrame({
            "source": label,
            "route_id": df["route_id"].astype(str),
            "hour": df["hour"].astype(int),
            "minutes": df["actual_travel_time"].astype(float),
            "distance_km": df["distance_km"].astype(float) if "distance_km" in df.columns else float("nan"),
            "date": df["date"].astype(str) if "date" in df.columns else "",
        }))
    if not frames:
        return pd.DataFrame(columns=["source", "route_id", "hour", "minutes", "distance_km", "date"])
    out = pd.concat(frames, ignore_index=True)
    out["slot"] = out["hour"].map(slot_of)
    return out


def reference_source(df: pd.DataFrame) -> str | None:
    present = set(df["source"])
    return next((s for s in REFERENCE_ORDER if s in present), None)


def by_slot(df: pd.DataFrame, ref: str | None) -> pd.DataFrame:
    """Tuyến x khung giờ x nguồn: trung bình, số dòng, tỉ lệ so với nguồn đối chiếu (cùng tuyến, cùng khung)."""
    g = df.groupby(["route_id", "slot", "source"])["minutes"].agg(["mean", "count"]).reset_index()
    if ref:
        ref_mean = g[g["source"] == ref].set_index(["route_id", "slot"])["mean"]
        g["ratio_vs_ref"] = [m / ref_mean.get((r, s), float("nan")) for r, s, m in zip(g["route_id"], g["slot"], g["mean"])]
    else:
        g["ratio_vs_ref"] = float("nan")
    order = {name: i for i, (name, _) in enumerate(SLOTS)}
    return g.sort_values(["route_id", "slot", "source"], key=lambda c: c.map(order) if c.name == "slot" else c)


def by_hour(df: pd.DataFrame) -> pd.DataFrame:
    return (df.groupby(["route_id", "hour", "source"])["minutes"].agg(["mean", "count"])
            .reset_index().sort_values(["route_id", "hour", "source"]))


def route_summary(df: pd.DataFrame, ref: str | None) -> pd.DataFrame:
    """Mỗi tuyến: quãng đường trung vị và tỉ lệ thời gian trung bình (theo các khung có đủ hai nguồn)."""
    rows = []
    osrm = pd.read_csv(OSRM_REF_FILE).set_index("route_id") if OSRM_REF_FILE.exists() else None
    slot_table = by_slot(df, ref)
    for route, part in df.groupby("route_id"):
        row = {"route_id": route}
        if osrm is not None and route in osrm.index:
            row["osrm_km"] = osrm.loc[route, "osrm_distance_km"]
        for label, *_ in SOURCES:
            src = part[part["source"] == label]
            if src.empty:
                continue
            row[f"{label}_km"] = src["distance_km"].median()
            row[f"{label}_n"] = len(src)
            ratios = slot_table[(slot_table["route_id"] == route) & (slot_table["source"] == label)]["ratio_vs_ref"]
            row[f"{label}_ratio"] = ratios.mean() if ratios.notna().any() else float("nan")
        rows.append(row)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
def write_markdown(df: pd.DataFrame, ref: str | None, weekdays_only: bool) -> str:
    names = {label: name for label, name, *_ in SOURCES}
    present = [label for label, *_ in SOURCES if label in set(df["source"])]
    lines = ["# So sánh các nguồn nhãn thời gian đi\n"]
    lines.append("Nguồn có dữ liệu: " + ", ".join(
        f"{names[s]} ({(df['source'] == s).sum()} dòng)" for s in present) + ".")
    if weekdays_only:
        lines.append("Chỉ tính thứ Hai đến thứ Sáu.")
    lines.append(f"\nNguồn đối chiếu: **{names[ref]}**. Tỉ lệ = thời gian trung bình của nguồn ÷ nguồn đối chiếu, "
                 "cùng tuyến và cùng khung giờ; 1,00 là khớp.\n" if ref else "")

    summary = route_summary(df, ref)
    header = ["Tuyến", "OSRM (km)"] + [f"{names[s]} (km)" for s in present]
    if ref:
        header += [f"{names[s]} / đối chiếu" for s in present if s != ref]
    lines += ["## Bảng 1. Quãng đường và độ lệch theo tuyến\n", "| " + " | ".join(header) + " |",
              "|" + "|".join(["---"] + ["---:"] * (len(header) - 1)) + "|"]
    for _, r in summary.iterrows():
        cells = [r["route_id"], vn(r.get("osrm_km"), 2)] + [vn(r.get(f"{s}_km"), 2) for s in present]
        if ref:
            cells += [vn(r.get(f"{s}_ratio"), 2) for s in present if s != ref]
        lines.append("| " + " | ".join(str(c) for c in cells) + " |")

    slot_table = by_slot(df, ref)
    lines += ["\n## Bảng 2. Thời gian trung bình (phút) theo khung giờ\n"]
    header = ["Tuyến", "Khung giờ"] + [names[s] for s in present]
    lines += ["| " + " | ".join(header) + " |", "|" + "|".join(["---", "---"] + ["---:"] * len(present)) + "|"]
    for (route, slot), part in slot_table.groupby(["route_id", "slot"], sort=False):
        means = part.set_index("source")
        cells = [route, slot] + [
            (f"{vn(means.loc[s, 'mean'])} (n={int(means.loc[s, 'count'])})" if s in means.index else "-")
            for s in present]
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("\nNguồn TomTom trực tiếp chỉ có những giờ đã thu; ô \"-\" là chưa có dữ liệu.")
    return "\n".join(lines) + "\n"


def plot(df: pd.DataFrame, path: Path) -> bool:
    try:
        import matplotlib
    except ImportError:
        print("[!] Chưa cài matplotlib, bỏ qua biểu đồ: pip install -r scripts/requirements-report.txt")
        return False
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 9.5,
        "axes.edgecolor": GRID, "axes.labelcolor": TEXT_2, "axes.titlecolor": TEXT,
        "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "xtick.color": TEXT_2, "ytick.color": TEXT_2,
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "axes.axisbelow": True,
        "legend.frameon": False, "savefig.dpi": 200,
    })
    hourly = by_hour(df)
    routes = sorted(hourly["route_id"].unique())
    fig, axes = plt.subplots(1, len(routes), figsize=(4.2 * len(routes), 3.8), sharey=True, squeeze=False)
    for ax, route in zip(axes[0], routes):
        part = hourly[hourly["route_id"] == route]
        for label, name, _, color in SOURCES:
            s = part[part["source"] == label]
            if s.empty:
                continue
            # Giờ không có dữ liệu để trống (không nối thẳng qua); số liệu cụ thể nằm ở Bảng 2
            line = s.set_index("hour")["mean"].reindex(range(24))
            ax.plot(line.index, line.values, color=color, linewidth=2, label=name)
            lone = line[line.notna() & line.shift(1).isna() & line.shift(-1).isna()]
            ax.plot(lone.index, lone.values, "o", color=color, markersize=4)
        ax.set_title(f"Tuyến {route}")
        ax.set_xticks(range(0, 24, 3))
        ax.set_xlim(-0.5, 24.5)
        ax.set_xlabel("Giờ khởi hành")
    axes[0][0].set_ylabel("Thời gian đi trung bình (phút)")
    axes[0][0].set_ylim(bottom=0)
    handles, labels = axes[0][0].get_legend_handles_labels()
    for ax in axes[0][1:]:
        for h, lab in zip(*ax.get_legend_handles_labels()):
            if lab not in labels:
                handles.append(h)
                labels.append(lab)
    fig.legend(handles, labels, loc="lower center", ncols=len(labels), bbox_to_anchor=(0.5, -0.02))
    fig.suptitle("Thời gian đi theo giờ trong ngày, mỗi nguồn nhãn", x=0.01, ha="left",
                 fontsize=12, fontweight="bold", color=TEXT)
    fig.tight_layout(rect=(0, 0.06, 1, 0.97))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="So sánh các nguồn nhãn thời gian đi")
    parser.add_argument("--weekdays-only", action="store_true", help="Chỉ tính thứ Hai - thứ Sáu")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args()

    df = load_sources(weekdays_only=args.weekdays_only)
    if df["source"].nunique() < 2:
        sys.exit("[LỖI] Cần ít nhất 2 nguồn dữ liệu để so sánh (vd. trips_history.csv và tomtom_live.csv).")
    ref = reference_source(df)
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)

    by_hour(df).rename(columns={"mean": "minutes_mean", "count": "n"}).to_csv(
        out / "so_sanh_nguon_gio.csv", index=False, encoding="utf-8-sig")
    by_slot(df, ref).rename(columns={"mean": "minutes_mean", "count": "n"}).to_csv(
        out / "so_sanh_nguon_khung.csv", index=False, encoding="utf-8-sig")
    md = write_markdown(df, ref, args.weekdays_only)
    if plot(df, out / "hinh6_so_sanh_nguon.png"):
        md += "\n![Thời gian đi theo giờ, mỗi nguồn](hinh6_so_sanh_nguon.png)\n"
    (out / "so_sanh_nguon.md").write_text(md, encoding="utf-8")

    summary = route_summary(df, ref)
    names = {label: name for label, name, *_ in SOURCES}
    print(f"Nguồn đối chiếu: {names[ref]}")
    for _, r in summary.iterrows():
        parts = [f"{names[s]} x{vn(r.get(f'{s}_ratio'), 2)}" for s, *_ in SOURCES
                 if s != ref and pd.notna(r.get(f"{s}_ratio", float("nan")))]
        print(f"  {r['route_id']}: " + (", ".join(parts) if parts else "chưa có khung giờ chung"))
    print(f"Đã xuất vào {out}")


if __name__ == "__main__":
    main()
