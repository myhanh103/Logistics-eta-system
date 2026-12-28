import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { API_BASE_URL, apiRequest } from "../services/api";

const labelNames = { map_estimate: "Map Estimate", map_api_forecast: "TomTom Forecast", map_api_live: "TomTom Live" };
const fmt = (x, n = 4) => (x == null ? "—" : Number(x).toLocaleString("vi-VN", { maximumFractionDigits: n }));
const modelNames = {
  baseline_osrm: "OSRM",
  baseline_route_mean: "Trung bình tuyến",
  rf_basic_direct: "RF Direct (7 feature)",
  rf_basic_factor: "RF Factor (7 feature)",
  rf_cyclical_direct: "RF Direct (chu kỳ)",
  rf_cyclical_factor: "RF Factor (chu kỳ)",
};
function Stat({ label, value, hint }) {
  return (
    <div className="min-w-0 rounded-xl border bg-card p-4">
      <div className="text-xs font-medium text-muted-foreground uppercase">{label}</div>
      <div className="my-2 text-2xl font-bold break-words">{value}</div>
      <p className="text-xs text-muted-foreground">{hint}</p>
    </div>
  );
}
function Table({ head, rows }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="bg-muted">
          <tr>
            {head.map((h) => (
              <th key={h} className="px-3 py-2 text-left whitespace-nowrap">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-b">
              {row.map((v, j) => (
                <td key={j} className="px-3 py-2 align-middle whitespace-nowrap">
                  {v}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export default function ResearchEvaluation() {
  const [protocol, setProtocol] = useState("period");
  const {
    data: d,
    error,
    isFetching,
    refetch,
  } = useQuery({ queryKey: ["eta-research-evaluation-v19"], queryFn: () => apiRequest("/model/research-metrics") });
  if (!d)
    return (
      <div className="rounded-xl border bg-card p-6">
        <h2 className="font-bold">Đánh giá mô hình ETA nghiên cứu</h2>
        <p className={error ? "text-destructive" : "text-muted-foreground"}>
          {error ? error.message : "Đang nạp kết quả từ bước 15–16..."}
        </p>
        {error && (
          <button className="mt-3 rounded-md border px-3 py-2" onClick={() => refetch()}>
            Tải lại
          </button>
        )}
      </div>
    );
  const comparison = d.validation
    .filter((r) => r.protocol === protocol)
    .sort((a, b) => Object.keys(labelNames).indexOf(a.label_type) - Object.keys(labelNames).indexOf(b.label_type));
  const maxMae = Math.max(1, ...comparison.flatMap((r) => [r.pooled_mae_min, r.selected_mae_min, r.baseline_mae_min]));
  const history = d.historical_test.filter((r) => r.protocol === protocol);
  const controlRows = comparison.reduce((s, r) => s + r.samples, 0);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-primary">
            Random Forest · Kết quả bước 13–16
          </p>
          <h1 className="text-2xl font-bold">Đánh giá mô hình ETA – 13 tuyến</h1>
          <p className="text-sm text-muted-foreground">So sánh trên cùng tập validation của từng tác vụ.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button className="rounded-md border px-3 py-2" onClick={() => refetch()} disabled={isFetching}>
            Tải lại
          </button>
          <a
            className="rounded-md bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground"
            href={API_BASE_URL + "/eta-demo"}
            target="_blank"
            rel="noopener noreferrer"
          >
            Mở demo ETA cải tiến
          </a>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          label="Mẫu lịch sử duy nhất"
          value={fmt(d.historical_rows, 0)}
          hint="Đã refit các model ứng viên từ dữ liệu lịch sử"
        />
        <Stat label="Tuyến cố định" value={d.routes} hint="Map Estimate: R1–R13; hai tác vụ API: R1–R3" />
        <Stat label="Model chuyên biệt" value={d.registry.length} hint="Estimate · Forecast · API Only" />
        <Stat label="Kiểm thử độc lập mới" value="Chưa có" hint="Không có nhãn chuyến xe đo thật" />
      </div>
      <div className="rounded-xl border border-amber-500/50 bg-amber-500/10 p-4 text-sm">
        <b>Phạm vi đánh giá:</b> MAE dưới đây là sai số so với nhãn proxy bản đồ trên tập validation dùng lựa chọn
        model. Không phải sai số thực tế hoặc kết quả kiểm thử sau khi refit toàn bộ. Các API vận hành và theo dõi GPS
        vẫn dùng model vận hành cũ.
      </div>
      <section className="rounded-xl border bg-card p-4">
        <h2 className="text-lg font-semibold">Cơ cấu dữ liệu</h2>
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          {d.sources.map((r, i) => (
            <div className="space-y-2" key={r.label_type}>
              <div className="flex justify-between gap-2 text-sm">
                <b>{labelNames[r.label_type]}</b>
                <span>{fmt(r.samples, 0)}</span>
              </div>
              <div className="h-2 rounded-full bg-muted">
                <div
                  className={"h-2 rounded-full " + ["bg-blue-600", "bg-teal-600", "bg-orange-500"][i]}
                  style={{ width: (100 * r.samples) / d.historical_rows + "%" }}
                />
              </div>
              <div className="text-xs text-muted-foreground">
                {r.routes} tuyến · {fmt((100 * r.samples) / d.historical_rows, 1)}%
              </div>
            </div>
          ))}
        </div>
        <p className="mt-3 text-sm text-muted-foreground">
          {fmt(d.review_rows, 0)} mẫu có cờ cần đối soát (không mặc định là sai). Không xóa mẫu để làm giảm MAE.
        </p>
      </section>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">Giao thức đánh giá:</span>
        {["period", "global"].map((p) => (
          <button
            key={p}
            onClick={() => setProtocol(p)}
            className={
              "rounded-md px-3 py-2 text-sm border " +
              (protocol === p ? "bg-primary text-primary-foreground" : "bg-card")
            }
          >
            {p === "period" ? "Period · theo giai đoạn" : "Global · theo thời gian toàn cục"}
          </button>
        ))}
      </div>
      <section className="rounded-xl border bg-card p-4">
        <h2 className="text-lg font-semibold">So sánh MAE trên validation (phút)</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {fmt(controlRows, 0)} mẫu validation trong giao thức đang chọn. Không cộng hai giao thức hoặc đổi tập mẫu khi
          so sánh.
        </p>
        {protocol === "global" && (
          <p className="mt-2 text-sm text-amber-700 dark:text-amber-300">Global không có validation Map Estimate.</p>
        )}
        <div className="mt-4 grid gap-4 lg:grid-cols-3">
          {comparison.map((r) => (
            <div key={r.label_type} className="space-y-2 rounded-lg border p-3">
              <div className="font-semibold">{labelNames[r.label_type]}</div>
              <div className="text-xs text-muted-foreground">
                {fmt(r.samples, 0)} mẫu · {r.routes} tuyến
              </div>
              {[
                ["RF gộp", r.pooled_mae_min, "bg-slate-400"],
                ["Baseline tốt nhất", r.baseline_mae_min, "bg-amber-500"],
                ["RF được chọn", r.selected_mae_min, "bg-emerald-600"],
              ].map(([name, v, color]) => (
                <div key={name}>
                  <div className="flex justify-between gap-1 text-sm">
                    <span>{name}</span>
                    <b>{fmt(v)}</b>
                  </div>
                  <div className="h-2.5 rounded-full bg-muted">
                    <div className={"h-2.5 rounded-full " + color} style={{ width: (100 * v) / maxMae + "%" }} />
                  </div>
                </div>
              ))}
              <div className="text-sm font-semibold text-emerald-700 dark:text-emerald-400">
                Giảm {fmt(r.reduction_pct, 2)}% so với RF gộp
              </div>
            </div>
          ))}
        </div>
        <div className="mt-5">
          <Table
            head={[
              "Nguồn nhãn",
              "Model chọn",
              "Số mẫu",
              "MAE (phút)",
              "RMSE (phút)",
              "Bias (phút)",
              "P90 AE",
              "Sai số ≤5 phút",
            ]}
            rows={comparison.map((r) => [
              labelNames[r.label_type],
              r.selected_model,
              fmt(r.samples, 0),
              fmt(r.selected_mae_min),
              fmt(r.selected_rmse_min),
              fmt(r.selected_bias_min),
              fmt(r.selected_p90_ae_min),
              fmt(r.selected_within_5_pct, 2) + "%",
            ])}
          />
        </div>
      </section>
      <section className="rounded-xl border bg-card p-4">
        <h2 className="text-lg font-semibold">Mô hình ứng viên đã đóng băng</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Mô hình API Only sử dụng Forecast và Live; không cộng các lượng mẫu fit để ra tổng số mẫu duy nhất. Demo tuyến
          cố định, không thay model vận hành.
        </p>
        <div className="mt-3">
          <Table
            head={["Tác vụ", "Model", "Mẫu fit", "Số tuyến", "Nguồn huấn luyện", "Test mới"]}
            rows={d.registry.map((r) => [
              labelNames[r.label_type],
              r.selected_model,
              fmt(r.fit_rows, 0),
              r.routes,
              r.training_label_types
                .split(";")
                .map((k) => labelNames[k] || k)
                .join(" + "),
              "Chưa đánh giá",
            ])}
          />
        </div>
        <p className="mt-3 text-xs text-muted-foreground">Đóng băng: {d.frozen_at_utc}</p>
      </section>
      <section className="rounded-xl border bg-card p-4">
        <h2 className="text-lg font-semibold">Kiểm thử lịch sử (bước 09, trước cải tiến)</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Bảng riêng cho cùng giao thức {protocol}. Không dùng các kết quả này làm MAE kiểm thử của mô hình đóng băng và
          không so sánh trực tiếp với validation bên trên.
        </p>
        <div className="mt-3">
          <Table
            head={["Model", "Số mẫu", "MAE (phút)", "RMSE (phút)", "Sai số ≤5 phút", "Sai số ≤10 phút"]}
            rows={history.map((r) => [
              modelNames[r.model] || r.model,
              fmt(r.samples, 0),
              fmt(r.mae_min),
              fmt(r.rmse_min),
              fmt(r.within_5_pct, 2) + "%",
              fmt(r.within_10_pct, 2) + "%",
            ])}
          />
        </div>
      </section>
    </div>
  );
}
