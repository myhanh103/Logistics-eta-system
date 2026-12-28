import { useState as useResearchViewState } from "react";
import ResearchEvaluation from "./ResearchEvaluation";
import { useQuery } from "@tanstack/react-query";
import { BrainCircuit, Database, FlaskConical, Info, RefreshCw, Target, Timer } from "lucide-react";

import { getModelMetrics } from "../services/modelApi";
import { EmptyState, ErrorAlert, PageHeader, StatCard } from "@/components/common";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";

// Mục tiêu đề tài: MAE <= 10 phút, >= 70% dự báo sai lệch <= 10 phút
const TARGET_MAE = 10;
const TARGET_WITHIN = 70;

const MODELS = [
  { key: "baseline_route_mean", label: "Baseline", hint: "Trung bình theo tuyến", color: "bg-muted-foreground/60" },
  { key: "rf_old_route_id", label: "RF cũ", hint: "Học theo route_id", color: "bg-warning" },
  { key: "rf_new_ratio", label: "RF mới", hint: "Hệ số kẹt xe × OSRM (đang dùng)", color: "bg-primary" },
];

const SOURCE_LABEL = {
  map_estimate: "Ước tính bản đồ (map_estimate)",
  map_api_forecast: "Dự báo TomTom (map_api_forecast)",
  map_api_live: "TomTom trực tiếp (map_api_live)",
  measured: "Đo thật (measured)",
};

const fmt = (v, digits = 2) => (v == null ? "—" : Number(v).toLocaleString("vi-VN", { maximumFractionDigits: digits }));

function bestKey(results, field, lowerIsBetter = true) {
  const entries = MODELS.map(({ key }) => [key, results?.[key]?.[field]]).filter(([, v]) => v != null);
  if (!entries.length) return null;
  return entries.sort((a, b) => (lowerIsBetter ? a[1] - b[1] : b[1] - a[1]))[0][0];
}

function MetricBars({ results, field, unit, max, lowerIsBetter = true, target }) {
  const best = bestKey(results, field, lowerIsBetter);
  return (
    <div className="grid gap-3.5">
      {MODELS.map(({ key, label, hint, color }) => {
        const value = results?.[key]?.[field];
        const width = value == null ? 0 : Math.min(100, (value / max) * 100);
        return (
          <div key={key} className="grid gap-1.5">
            <div className="flex items-baseline justify-between text-sm">
              <span className="font-medium">
                {label} <span className="text-muted-foreground text-xs font-normal">· {hint}</span>
              </span>
              <span className={cn("font-mono tabular-nums", key === best && "font-semibold")}>
                {fmt(value, 1)} {unit}
                {key === best && (
                  <Badge variant="success" className="ml-2 font-sans">
                    Tốt nhất
                  </Badge>
                )}
              </span>
            </div>
            <div className="bg-muted relative h-2.5 overflow-hidden rounded-full">
              <div
                className={cn("h-full rounded-full transition-all duration-300", color)}
                style={{ width: `${width}%` }}
              />
              {target != null && (
                <div
                  className="bg-foreground/80 absolute top-0 h-full w-0.5"
                  style={{ left: `${Math.min(100, (target / max) * 100)}%` }}
                  title={`Mục tiêu: ${target} ${unit}`}
                />
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function CompareTable({ rows, firstColumn }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>{firstColumn}</TableHead>
          {MODELS.map((m) => (
            <TableHead key={m.key} className="text-right">
              {m.label}
            </TableHead>
          ))}
          <TableHead className="text-right">Số chuyến</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map(([name, res]) => {
          const best = bestKey(res, "mae_min");
          return (
            <TableRow key={name}>
              <TableCell className="font-medium">{name}</TableCell>
              {MODELS.map((m) => (
                <TableCell
                  key={m.key}
                  className={cn("text-right font-mono tabular-nums", m.key === best && "text-success font-semibold")}
                >
                  {fmt(res?.[m.key]?.mae_min)}
                </TableCell>
              ))}
              <TableCell className="text-muted-foreground text-right font-mono tabular-nums">
                {res?.rf_new_ratio?.n ?? "—"}
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}

function LegacyModelEvaluationPage() {
  // Server Cache: báo cáo đánh giá model lấy từ API, cache lại thay vì gọi mỗi lần vào trang.
  const {
    data,
    isFetching: loading,
    error: queryError,
    refetch,
  } = useQuery({
    queryKey: ["model-metrics"],
    queryFn: getModelMetrics,
  });
  const error = queryError?.message || "";

  const overall = data?.metrics?.time_split?.overall;
  const bySource = data?.metrics?.time_split?.by_source || {};
  const loro = data?.metrics?.leave_one_route_out || {};
  const byTimeSlot = data?.metrics?.time_split?.by_time_slot || {};
  const newModel = overall?.rf_new_ratio;
  const approxReference = Object.keys(data?.reference || {}).some((k) => k !== "osrm");
  const benchmark = data?.latest_benchmark;
  const hasMeasured = Boolean(bySource.measured);

  const maePass = newModel?.mae_min != null && newModel.mae_min <= TARGET_MAE;
  const withinPass = newModel?.within_10min_pct != null && newModel.within_10min_pct >= TARGET_WITHIN;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Hiệu năng mô hình · Random Forest"
        title="Đánh giá mô hình dự báo ETA"
        description="So sánh Baseline với Random Forest theo MAE và tỷ lệ dự báo sai lệch không quá 10 phút."
        actions={
          <Button variant="outline" onClick={() => refetch()} disabled={loading}>
            <RefreshCw className={loading ? "animate-spin" : ""} />
            Tải lại
          </Button>
        }
      />

      {/* STEP17_ETA_DEMO_BEGIN */}
      <div className="rounded-xl border p-4 space-y-2">
        <h2 className="font-semibold">Demo mô hình ETA cải tiến · 13 tuyến cố định</h2>
        <p className="text-sm text-muted-foreground">
          Random Forest chuyên biệt theo tác vụ. Kết quả validation, chưa có test độc lập sau đóng băng. Các chỉ số bên
          dưới thuộc model web cũ; không phải kết quả của model demo mới.
        </p>
        <a
          className="inline-flex rounded-md bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground"
          href={(import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "") + "/eta-demo"}
          target="_blank"
          rel="noopener noreferrer"
        >
          Mở demo ETA cải tiến
        </a>
      </div>
      {/* STEP17_ETA_DEMO_END */}

      <ErrorAlert title="Chưa có dữ liệu đánh giá">{error}</ErrorAlert>

      {loading && (
        <div className="grid gap-4 sm:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-28 rounded-xl" />
          ))}
          <Skeleton className="h-80 rounded-xl sm:col-span-4" />
        </div>
      )}

      {!loading && data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="MAE model đang dùng"
              value={`${fmt(newModel?.mae_min)} phút`}
              hint={`Mục tiêu ≤ ${TARGET_MAE} phút · ${maePass ? "Đạt chuẩn" : "Chưa đạt"}`}
              icon={Target}
              tone={maePass ? "success" : "destructive"}
              valueClassName={maePass ? "text-success" : "text-destructive"}
            />
            <StatCard
              label="Sai lệch ≤ 10 phút"
              value={`${fmt(newModel?.within_10min_pct, 1)}%`}
              hint={`Mục tiêu ≥ ${TARGET_WITHIN}% · ${withinPass ? "Đạt chuẩn" : "Chưa đạt"}`}
              icon={FlaskConical}
              tone={withinPass ? "success" : "destructive"}
              valueClassName={withinPass ? "text-success" : "text-destructive"}
            />
            <StatCard
              label="Dữ liệu huấn luyện"
              value={`${fmt(data.rows, 0)} chuyến`}
              hint={Object.entries(data.rows_by_source || {})
                .map(([k, v]) => `${k}: ${v}`)
                .join(" · ")}
              icon={Database}
            />
            <StatCard
              label="Phiên bản Model"
              value={data.version || "—"}
              hint={`Train lúc ${data.trained_at ? new Date(data.trained_at).toLocaleString("vi-VN") : "—"}${
                data.model_loaded ? "" : " · CHƯA NẠP ĐƯỢC"
              }`}
              icon={BrainCircuit}
              valueClassName="text-base font-mono font-semibold"
            />
          </div>

          <Alert>
            <Info />
            <AlertTitle>Đọc kết quả thế nào?</AlertTitle>
            <AlertDescription>
              <p>
                {hasMeasured
                  ? "Chỉ dòng “Đo thật (measured)” phản ánh độ chính xác thực tế; các nguồn còn lại là ước tính của bản đồ."
                  : "Nhãn hiện là ước tính của bản đồ, chưa có dữ liệu đo thật: kết quả cho thấy model học lại ước tính của bản đồ tốt đến đâu, chưa phải độ chính xác thực tế."}
              </p>
              {approxReference && (
                <p className="text-warning">
                  Thời gian tham chiếu có phần xấp xỉ (không phải OSRM). Train lại trên máy có mạng để dùng OSRM.
                </p>
              )}
            </AlertDescription>
          </Alert>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="shadow-xs">
              <CardHeader>
                <CardTitle>Sai số trung bình (MAE)</CardTitle>
                <CardDescription>
                  Tập test chia theo thời gian, {overall?.rf_new_ratio?.n ?? 0} chuyến. Vạch đứng là mục tiêu{" "}
                  {TARGET_MAE} phút. Thấp hơn là tốt hơn.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <MetricBars
                  results={overall}
                  field="mae_min"
                  unit="phút"
                  max={Math.max(TARGET_MAE * 1.2, ...MODELS.map((m) => overall?.[m.key]?.mae_min || 0))}
                  target={TARGET_MAE}
                />
              </CardContent>
            </Card>

            <Card className="shadow-xs">
              <CardHeader>
                <CardTitle>Tỷ lệ dự báo sai lệch ≤ 10 phút</CardTitle>
                <CardDescription>Vạch đứng là mục tiêu {TARGET_WITHIN}%. Cao hơn là tốt hơn.</CardDescription>
              </CardHeader>
              <CardContent>
                <MetricBars
                  results={overall}
                  field="within_10min_pct"
                  unit="%"
                  max={100}
                  lowerIsBetter={false}
                  target={TARGET_WITHIN}
                />
              </CardContent>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="shadow-xs">
              <CardHeader>
                <CardTitle>MAE theo nguồn dữ liệu (phút)</CardTitle>
                <CardDescription>Dữ liệu TomTom chỉ dùng để train nên không có trong bảng này.</CardDescription>
              </CardHeader>
              <CardContent>
                {Object.keys(bySource).length ? (
                  <CompareTable
                    firstColumn="Nguồn"
                    rows={Object.entries(bySource).map(([k, v]) => [SOURCE_LABEL[k] || k, v])}
                  />
                ) : (
                  <EmptyState>Không có dữ liệu.</EmptyState>
                )}
              </CardContent>
            </Card>

            <Card className="shadow-xs">
              <CardHeader>
                <CardTitle>Tuyến chưa từng thấy (MAE, phút)</CardTitle>
                <CardDescription>
                  Bỏ 1 tuyến khỏi dữ liệu train rồi dự báo tuyến đó, giống khi website gặp tuyến OSRM mới.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {Object.keys(loro).length ? (
                  <CompareTable
                    firstColumn="Tuyến bị bỏ ra"
                    rows={Object.entries(loro).map(([k, v]) => [`Tuyến ${k}`, v])}
                  />
                ) : (
                  <EmptyState>Không có dữ liệu.</EmptyState>
                )}
              </CardContent>
            </Card>
          </div>

          <Card className="shadow-xs">
            <CardHeader>
              <CardTitle>MAE theo khung giờ (phút)</CardTitle>
              <CardDescription>Model sai nhiều nhất vào khung giờ nào. Tập test chia theo thời gian.</CardDescription>
            </CardHeader>
            <CardContent>
              {Object.keys(byTimeSlot).length ? (
                <CompareTable firstColumn="Khung giờ" rows={Object.values(byTimeSlot).map((v) => [v.label, v])} />
              ) : (
                <EmptyState>
                  Chưa có. Train lại bằng eta_model/training/train_route_eta_model.py để có bảng này.
                </EmptyState>
              )}
            </CardContent>
          </Card>

          <Card className="shadow-xs">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Timer className="text-primary size-4" /> Thời gian phản hồi API
              </CardTitle>
              <CardDescription>
                {benchmark
                  ? `Đo lúc ${new Date(benchmark.measured_at).toLocaleString("vi-VN")}, ${benchmark.requests_per_api} lần mỗi API, máy chủ ${benchmark.base_url}.`
                  : "Chưa đo. Chạy: python scripts/benchmark_api.py (backend phải đang chạy)."}
              </CardDescription>
            </CardHeader>
            {benchmark && (
              <CardContent>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>API</TableHead>
                      <TableHead className="text-right">Thành công</TableHead>
                      <TableHead className="text-right">Trung bình</TableHead>
                      <TableHead className="text-right">p50</TableHead>
                      <TableHead className="text-right">p95</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {Object.entries(benchmark.results || {}).map(([name, r]) => (
                      <TableRow key={name}>
                        <TableCell className="font-mono text-xs font-medium">{name}</TableCell>
                        <TableCell className="text-right font-mono tabular-nums">
                          {r.ok}/{r.n}
                        </TableCell>
                        <TableCell className="text-right font-mono tabular-nums">{fmt(r.mean_ms, 0)} ms</TableCell>
                        <TableCell className="text-right font-mono tabular-nums">{fmt(r.p50_ms, 0)} ms</TableCell>
                        <TableCell className="text-right font-mono tabular-nums">{fmt(r.p95_ms, 0)} ms</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            )}
          </Card>

          {data.note && <p className="text-muted-foreground text-xs">Ghi chú: {data.note}</p>}
        </>
      )}
    </div>
  );
}

export default function ModelEvaluationPage() {
  const [view, setView] = useResearchViewState("research");
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2 rounded-lg border bg-card p-3">
        <Button variant={view === "research" ? "default" : "outline"} onClick={() => setView("research")}>
          Nghiên cứu ETA · 13 tuyến
        </Button>
        <Button variant={view === "legacy" ? "default" : "outline"} onClick={() => setView("legacy")}>
          Model vận hành cũ
        </Button>
      </div>
      {view === "research" ? (
        <ResearchEvaluation />
      ) : (
        <div className="space-y-3">
          <div className="rounded-lg border border-amber-500/50 bg-amber-500/10 p-3 text-sm">
            Đánh giá model vận hành web (không phải mô hình ứng viên nghiên cứu).
          </div>
          <LegacyModelEvaluationPage />
        </div>
      )}
    </div>
  );
}
