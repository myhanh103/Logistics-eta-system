"""16. Build the final data-processing and modelling submission report.

Read validated CSV/JSON artifacts from previous steps. No new data,
predictions, model fitting, notebook exports or deployment.
"""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

LABELS = {"map_estimate": "Map Estimate", "map_api_forecast": "TomTom Forecast",
          "map_api_live": "TomTom Live"}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def markdown_table(df, decimals=4):
    """Avoid an extra tabulate dependency."""
    def cell(x):
        if pd.isna(x):
            return "—"
        if isinstance(x, (float, np.floating)):
            return f"{x:.{decimals}f}"
        return str(x).replace("|", r"\|").replace("\n", " ")
    return "\n".join(["| " + " | ".join(map(cell, df.columns)) + " |",
                      "| " + " | ".join(["---"] * len(df.columns)) + " |"] +
                     ["| " + " | ".join(map(cell, row)) + " |"
                      for row in df.itertuples(index=False, name=None)])


def main():
    out = Path(__file__).resolve().parent / "output"
    s15 = "15_submission_evaluation/"
    inputs = {}
    def track(rel):
        rel = str(rel).replace("\\", "/")
        path = out / rel
        if not path.is_file():
            raise FileNotFoundError(f"Missing {path}; complete the corresponding previous step.")
        inputs[rel] = sha(path)
        return path
    def read(rel):
        return pd.read_csv(track(rel), low_memory=False)
    def load(rel):
        return json.loads(track(rel).read_text(encoding="utf-8"))
    def require(condition, message):
        if not condition:
            raise ValueError(message)

    manifest = load(s15 + "15_evaluation_manifest.json")
    require(manifest["stage"] == "SUBMISSION_EVIDENCE_COMPLETE_NEW_HOLDOUT_PENDING"
            and manifest["final_frozen_test"] == "NOT_EVALUATED"
            and not manifest["refit"] and not manifest["new_predictions"],
            "Wrong step 15 version. Run the new submission version first.")
    for name, digest in manifest["input_sha256"].items():
        require(sha(track(name)) == digest, "Step 15 input changed: " + name)
    for name, digest in manifest["output_sha256"].items():
        require(sha(track(s15 + name)) == digest, "Step 15 output changed: " + name)
    old = read(s15 + "15_historical_test_metrics.csv")
    dev = read(s15 + "15_development_validation_metrics.csv")
    comparison = read(s15 + "15_same_validation_comparison.csv")
    registry = read(s15 + "15_model_registry.csv")
    clean = read("03_cleaning_summary.csv").iloc[0]
    source = read("10_label_source_audit/10_source_profile.csv")
    routes = read("11_route_quality_review/11_route_registry.csv")
    split = read("07_splits/07_split_summary.csv")
    features = load("06_feature_schema.json")
    policy = load("12_data_quality_improvement/12_candidate_manifest.json")
    candidate = read("12_data_quality_improvement/12_candidate_summary.csv")
    frozen = load("14_model_selection/14_frozen_manifest.json")
    require(len(routes) == clean.routes_after
            and source.samples.sum() == routes.samples.sum() == clean.rows_after == manifest["historical_rows"],
            "Dataset counts differ between steps.")
    require(set(source.label_type) == set(LABELS), "Unexpected label types.")
    require(routes.route_id.is_unique and source.label_type.is_unique, "Duplicate route/source summaries.")
    n = int(clean.rows_after)
    source["percent"] = source.samples / n * 100
    total_review = int(routes.review_union.sum())
    check_files = {
        4: "04_validation_report.csv", 6: "06_feature_checks.csv",
        7: "07_splits/07_split_checks.csv", 8: "08_training/08_training_checks.csv",
        9: "09_evaluation/09_evaluation_checks.csv", 10: "10_label_source_audit/10_audit_checks.csv",
        11: "11_route_quality_review/11_quality_checks.csv", 12: "12_data_quality_improvement/12_quality_checks.csv",
        13: "13_retraining_validation/13_validation_checks.csv", 14: "14_model_selection/14_selection_checks.csv",
        15: s15 + "15_evaluation_checks.csv",
    }
    checks = {}
    for step, file in check_files.items():
        d = read(file)
        require(len(d) > 0 and d.status.isin(["PASS", "WARN"]).all(), f"Invalid or failed checks in step {step}")
        checks[step] = (int(d.status.eq("PASS").sum()), int(d.status.eq("WARN").sum()))

    stages = [
        (1, "Hiểu dữ liệu", "Khảo sát nguồn, cột, kiểu dữ liệu, tuyến và thời gian."),
        (2, "Kiểm tra chất lượng", "Kiểm tra trùng lặp, thiếu, giá trị bất thường và nguồn nhãn."),
        (3, "Làm sạch", f"Giữ {n:,} dòng; bỏ {int(clean.columns_removed)} cột thời tiết không sử dụng."),
        (4, "Kiểm định", "Đạt kiểm định cấu trúc; giữ cảnh báo nghiệp vụ, không tự sửa nhãn."),
        (5, "EDA", "Phân tích phân bố ETA, tuyến, thời gian, khác biệt nguồn và độ phủ."),
        (6, "Tạo đặc trưng", "7 đặc trưng cơ bản, 9 đặc trưng chu kỳ; loại target và metadata khỏi X."),
        (7, "Chia dữ liệu", "Hai giao thức thời gian period và global, không trộn các tập."),
        (8, "Huấn luyện ban đầu", "Random Forest và baseline, chỉ fit train."),
        (9, "Đánh giá ban đầu", "Lưu dự đoán và chỉ số test lịch sử trước khi cải tiến."),
        (10, "Kiểm toán nguồn nhãn", "Tách tính chất Map Estimate, TomTom Forecast, TomTom Live."),
        (11, "Rà soát tuyến", f"{total_review:,} mẫu cần đối soát; không tự động xóa hoặc sửa."),
        (12, "Cải tiến dữ liệu", "Tạo các chính sách chọn nguồn, cân bằng nguồn và trọng số QC trên dev fit."),
        (13, "Huấn luyện lại", "So sánh chính sách cùng tập validation theo từng nguồn."),
        (14, "Chọn và đóng băng", "Chọn mô hình theo tác vụ, refit toàn bộ dữ liệu lịch sử; chưa triển khai."),
        (15, "Tổng hợp đánh giá", "Tái tính chỉ số từ dự đoán đã lưu, không dự đoán mới; test mới chưa có."),
        (16, "Báo cáo cuối", "Tổng hợp minh chứng, biểu đồ, giới hạn và hướng phát triển."),
    ]
    pipeline = pd.DataFrame([dict(step=f"{i:02}", stage=name, result=note,
                                  pass_checks=checks[i][0] if i in checks else None,
                                  warn_checks=checks[i][1] if i in checks else None, status="COMPLETE_FOR_SUBMISSION")
                             for i, name, note in stages])

    dest = out / "16_final_report"
    dest.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    old_all = old[old.label_type.eq("all")].copy()
    # Separate historical test protocols; labels are in minutes, not accuracy percentages.
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.4), sharey=True)
    order = ["baseline_osrm", "baseline_route_mean", "rf_basic_direct", "rf_basic_factor",
             "rf_cyclical_direct", "rf_cyclical_factor"]
    for ax, p in zip(axes, ["period", "global"]):
        g = old_all[old_all.protocol.eq(p)].set_index("model").loc[order]
        bars = ax.barh(order, g.mae_min, color=["#64748b", "#64748b"] + ["#2878a5"] * 4)
        ax.bar_label(bars, fmt="%.2f", padding=3, fontsize=9)
        ax.set_xlim(0, max(g.mae_min) * 1.20)
        ax.set_title(f"{p.upper()} | n = {int(g.samples.iloc[0]):,}")
        ax.set_xlabel("MAE (phút)")
        ax.invert_yaxis() if p == "period" else None
        ax.grid(axis="x", alpha=.2)
        ax.set_axisbelow(True)
    fig.suptitle("Kiểm thử lịch sử – bước 09 (trước khi refit toàn bộ)", fontweight="bold")
    fig.tight_layout()
    fig.savefig(dest / "16_historical_test_mae.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(12.2, 5.4), sharey=True)
    for ax, p in zip(axes, ["period", "global"]):
        g = comparison[comparison.protocol.eq(p)].set_index("label_type").reindex(LABELS)
        g = g.dropna(subset=["samples"])
        x = np.arange(len(g))
        for offset, col, label, color in [(-.25, "pooled_mae_min", "RF gộp nguồn", "#7890a5"),
                                          (0, "baseline_mae_min", "Baseline tốt nhất", "#f1ad43"),
                                          (.25, "selected_mae_min", "RF được chọn", "#168578")]:
            bars = ax.bar(x + offset, g[col], width=.23, label=label, color=color)
            ax.bar_label(bars, fmt="%.2f", fontsize=8, padding=2)
        ax.set_xticks(x, [LABELS[l] + f"\nn={int(g.loc[l, 'samples'])}" for l in g.index])
        ax.set_title(p.upper() + (" – chỉ 2 nguồn API" if p == "global" else " – cả 3 nguồn"))
        ax.set_ylim(0, comparison[["pooled_mae_min", "baseline_mae_min", "selected_mae_min"]].max().max() * 1.18)
        ax.grid(axis="y", alpha=.2)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("MAE (phút)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(.5, .01))
    fig.suptitle("Cải tiến trên cùng tập validation – bước 13/14", fontweight="bold")
    fig.tight_layout(rect=[0, .09, 1, .95])
    fig.savefig(dest / "16_validation_improvement.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 3.7))
    bars = ax.barh(source.label_type.map(LABELS), source.samples, color=["#2878a5", "#168578", "#f1ad43"])
    ax.bar_label(bars, labels=[f"{int(r.samples):,}  ({r.percent:.1f}%)" for r in source.itertuples()], padding=4)
    ax.invert_yaxis()
    ax.set_xlim(0, source.samples.max() * 1.28)
    ax.set_xlabel("Số mẫu")
    ax.set_title(f"Cơ cấu {n:,} nhãn lịch sử", fontweight="bold")
    fig.tight_layout()
    fig.savefig(dest / "16_source_distribution.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # Report values come directly from verified outputs. Keep separate denominators.
    old_table = old_all[["protocol", "model", "samples", "mae_min", "rmse_min", "bias_min", "within_5_pct"]]
    compare_table = comparison[["protocol", "label_type", "samples", "routes", "selected_model",
                                "pooled_mae_min", "selected_mae_min", "baseline_mae_min",
                                "reduction_pct", "selected_rmse_min", "selected_within_5_pct"]]
    strategy = dev[dev.label_type.ne("all") & dev.model.isin(["pooled_control", "qc_weighted", "source_balanced"])]
    strategy_table = strategy.pivot(index=["protocol", "label_type", "samples"], columns="model", values="mae_min").reset_index()
    source_table = source[["label_type", "samples", "percent", "routes", "first_time", "last_time", "median_eta_min"]]
    route_table = routes[["route_id", "samples", "review_union", "recorded_below_straight",
                          "distance_gap_gt20", "snap_gt100", "endpoint_only"]]
    best_old = old_all.loc[old_all.groupby("protocol").mae_min.idxmin(), ["protocol", "model", "mae_min"]]
    report = f"""# Báo cáo tổng hợp quy trình xử lý dữ liệu và mô hình ETA

## 1. Mục tiêu và phạm vi
Ước tính thời gian di chuyển trên {int(clean.routes_after)} tuyến cố định bằng Random Forest.
Dữ liệu gồm {n:,} nhãn ước tính/dự báo từ bản đồ, không có nhãn đo bằng phương tiện thực tế.
Đây là báo cáo kết thúc thực nghiệm trên dữ liệu lịch sử, không phải chứng nhận mô hình chạy thực tế.

## 2. Quy trình thực hiện
{markdown_table(pipeline[["step", "stage", "result"]])}

## 3. Dữ liệu và chất lượng
{markdown_table(source_table, 2)}

![Cơ cấu nguồn](16_source_distribution.png)

Giữ {int(clean.rows_after):,}/{int(clean.rows_before):,} mẫu; số cột từ {int(clean.columns_before)} xuống {int(clean.columns_after)}.
Loại: {str(clean.removed_column_names).replace(";", ", ")}.
Số mẫu cần đối soát ở bước 11: **{total_review:,} ({total_review/n*100:.2f}%)**.
Cảnh báo không đồng nghĩa mẫu sai; không tự sửa ETA, OSRM hoặc bỏ mẫu.

{markdown_table(route_table)}

## 4. Đặc trưng, nhãn và chia dữ liệu
- X: {", ".join(features["baseline_features"])}.
- One-hot route_id được fit trong tập huấn luyện; không mã hóa số thứ tự tuyến.
- Nhãn đích: hệ số = ETA bản đồ / thời gian OSRM; ETA dự đoán = hệ số dự đoán × thời gian OSRM.
- Loại bỏ biến nhãn đích, nguồn nhãn, metadata và biến suy ra trực tiếp từ nhãn khỏi X.
- period: chia theo thời gian trong từng giai đoạn, không phải dự báo tương lai toàn cục.
- global: train trước test toàn cục, nhưng test chỉ bao phủ API trên 3 tuyến.
- Validation bước 13 nằm trong train lịch sử; hai giao thức không được cộng gộp.

{markdown_table(split[["protocol", "subset", "samples", "routes", "label_types", "first_time", "last_time"]])}

## 5. Kiểm thử lịch sử – bước 09
MAE = trung bình |dự đoán − nhãn|; RMSE = căn bậc hai trung bình bình phương sai số.
Bias = dự đoán − nhãn; dương là dự đoán cao hơn nhãn. Các chỉ số sai số tính bằng phút, within_5_pct là tỷ lệ mẫu sai số không quá 5 phút.
Số liệu dưới đây tính lại từ dự đoán lưu trước refit. Không chọn mô hình cải tiến bằng tập test này.

{markdown_table(old_table)}

![MAE test lịch sử](16_historical_test_mae.png)

Mô hình có MAE thấp nhất theo từng test lịch sử:
{markdown_table(best_old)}
Do đó không thể khẳng định Random Forest gộp nguồn tốt hơn baseline ở bước 09.

## 6. Cải tiến chiến lược dữ liệu – bước 12/13
Cùng một cấu hình Random Forest và bộ đặc trưng cơ bản, thay đổi dữ liệu fit:
- pooled_control: gộp các nguồn.
- qc_weighted: giảm trọng số các mẫu có cờ cảnh báo; không xóa mẫu.
- source_balanced: cân bằng tổng trọng số theo loại nhãn.
- estimate_only, forecast_only, live_only và api_only: chọn phạm vi nguồn phù hợp tác vụ.
- QC rule: {policy["qc_weight_rule"]} Trọng số chỉ là giả thuyết thực nghiệm, không phải xác suất đúng.
- Source rule: {policy["source_weight_rule"]}

MAE của ba chính sách gộp trên cùng tập validation của từng tác vụ:
{markdown_table(strategy_table)}

## 7. Lựa chọn mô hình – bước 13/14
So sánh **trên đúng cùng validation IDs** trong từng giao thức, từng loại nhãn.
reduction_pct = 100 × (MAE RF gộp − MAE RF được chọn) / MAE RF gộp.
Không lấy tỷ lệ giảm giữa bước 09 và bước 13 vì khác tập đánh giá.

{markdown_table(compare_table)}

![Cải tiến MAE validation](16_validation_improvement.png)

Giảm MAE ở validation cho thấy tách tác vụ theo nguồn là hướng phù hợp hơn cho dữ liệu này;
chưa chứng minh khả năng tổng quát hóa sau selection/refit.
Global không có validation Map Estimate nên không báo MAE cho tác vụ đó.

## 8. Mô hình cuối cùng và lưu trữ
{markdown_table(registry[["label_type", "selected_model", "fit_rows", "routes", "training_label_types", "independent_test", "status"]])}

Tham số RF: {json.dumps(frozen["rf_params"], ensure_ascii=False)}.
Đóng băng: {frozen["frozen_at_utc"]}.
Mô hình API Only dùng cả Forecast và Live, nên các lượng mẫu huấn luyện không cộng thành tổng số mẫu duy nhất.
Bước 14 refit cả dữ liệu test cũ. Không dùng dữ liệu đã fit để tạo thêm số liệu test.
Model ở output/14_model_selection/frozen_models; không thay model website.

## 9. Kiểm tra và giới hạn
{markdown_table(pipeline.loc[pipeline.pass_checks.notna(), ["step", "pass_checks", "warn_checks"]], 0)}

Các kiểm tra PASS xác nhận tính nhất quán kỹ thuật trong phạm vi kiểm tra, không bảo đảm chất lượng nghiệp vụ.
- Các nhãn đều là proxy bản đồ; chưa có đối chứng bằng chuyến xe thực tế.
- Dữ liệu nguồn, tuyến và thời gian không đồng nhất; kết quả có thể chịu ảnh hưởng của khác biệt phân bố.
- Hình học tuyến, các sai lệch khoảng cách và điểm snap vẫn cần xác minh; historical Map Estimate chưa xác định phương tiện.
- Dữ liệu TomTom chỉ có 3 tuyến; không suy rộng kết quả API sang 10 tuyến còn lại.
- Validation đã được dùng để lựa chọn; tập test sau đóng băng không có do giới hạn thời gian.

## 10. Kết luận
Hoàn thành phân tích, xử lý, huấn luyện, so sánh, chọn và đóng băng mô hình ứng viên
trên dữ liệu lịch sử. Kết quả giảm MAE được ghi nhận trên tập validation cùng mẫu.
Kiểm thử độc lập sau khi đóng băng: **NOT_EVALUATED**.
Đánh giá thời gian xe thực: **NOT_AVAILABLE**.
Hướng tiếp theo: xác minh hình học tuyến, thu thập chuyến đi độc lập và đánh giá mô hình đã khóa trước triển khai.
Không điền nhãn giả, không ghi đè mô hình website, không xuất notebook.
"""
    require(all(sha(out / rel) == h for rel, h in inputs.items()), "An input changed during reporting.")
    tables = {"16_pipeline_summary.csv": pipeline, "16_source_summary.csv": source,
              "16_route_quality.csv": routes, "16_candidate_scope.csv": candidate,
              "16_historical_test_summary.csv": old_table, "16_validation_comparison.csv": compare_table,
              "16_validation_policy_summary.csv": strategy_table, "16_model_summary.csv": registry}
    for name, table in tables.items():
        table.to_csv(dest / name, index=False, encoding="utf-8-sig")
    (dest / "16_final_report.md").write_text(report, encoding="utf-8")
    files = list(tables) + ["16_final_report.md", "16_source_distribution.png",
                            "16_historical_test_mae.png", "16_validation_improvement.png"]
    record = dict(stage="SUBMISSION_REPORT_COMPLETE", created_at_utc=datetime.now(timezone.utc).isoformat(),
                  historical_rows=n, route_count=len(routes), review_rows=total_review,
                  final_frozen_test="NOT_EVALUATED", measured_vehicle_test="NOT_AVAILABLE",
                  no_refit_or_new_predictions=True, website_changed=False, notebook_updated=False,
                  input_sha256=inputs, output_sha256={f: sha(dest / f) for f in files})
    (dest / "16_report_manifest.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print("===== 16. FINAL SUBMISSION REPORT =====")
    print(f"Historical rows: {n} | routes: {len(routes)} | review rows: {total_review}")
    print("Historical test evidence: VERIFIED | Controlled validation evidence: VERIFIED")
    print("Independent frozen test: NOT_EVALUATED | Measured vehicle test: NOT_AVAILABLE")
    print("Report complete. No new predictions, no refit, no notebook or website changes.")
    for name in files + ["16_report_manifest.json"]:
        print("Da xuat:", dest / name)


if __name__ == "__main__":
    main()
