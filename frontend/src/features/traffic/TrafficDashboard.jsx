import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Database, Download, Filter, Gauge, Loader2, RefreshCw, Rows3, SearchX } from "lucide-react";

import { getTrafficSummary } from "./trafficApi";
import { EmptyState, ErrorAlert, PageHeader, StatCard } from "@/shared/common";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/shared/ui/card";
import { Label } from "@/shared/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/shared/ui/select";
import { Skeleton } from "@/shared/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";
import { cn } from "@/shared/utils";

const ROUTE_OPTIONS = ["R1", "R2", "R3"];
const TIME_SLOT_OPTIONS = [
  ["sang_som", "Sáng sớm"],
  ["cao_diem_sang", "Cao điểm sáng"],
  ["trua", "Trưa"],
  ["cao_diem_chieu", "Cao điểm chiều"],
  ["toi", "Tối"],
  ["dem", "Đêm"],
];
const TIME_SLOT_LABEL = Object.fromEntries(TIME_SLOT_OPTIONS);
const ALL = "all";

function speedTone(speed) {
  if (speed < 15) return "bg-destructive";
  if (speed < 25) return "bg-warning";
  return "bg-success";
}

function speedCategory(speed) {
  if (speed < 15) return "jam";
  if (speed < 25) return "slow";
  return "free";
}

function speedStatus(speed) {
  if (speed < 15) return { label: "Ùn tắc", variant: "destructive" };
  if (speed < 25) return { label: "Chậm", variant: "warning" };
  return { label: "Thông thoáng", variant: "success" };
}

const FIRST_ROWS = 12;

export default function TrafficDashboard({ trafficFilter }) {
  const [route, setRoute] = useState(trafficFilter?.route || ALL);
  const [slot, setSlot] = useState(trafficFilter?.slot || ALL);
  const [statusFilter, setStatusFilter] = useState(null);
  const [showAll, setShowAll] = useState(false);
  const [applied, setApplied] = useState({
    route: trafficFilter?.route || ALL,
    slot: trafficFilter?.slot || ALL,
  });

  useEffect(() => {
    const r = trafficFilter?.route || ALL;
    const s = trafficFilter?.slot || ALL;
    setRoute(r);
    setSlot(s);
    setApplied({ route: r, slot: s });
  }, [trafficFilter?.route, trafficFilter?.slot, trafficFilter?.ts]);

  function applyFilter(nextRoute = route, nextSlot = slot) {
    setApplied({ route: nextRoute, slot: nextSlot });
  }

  const {
    data: result,
    isFetching: loading,
    error: queryError,
    refetch,
  } = useQuery({
    queryKey: ["traffic-summary", applied.route, applied.slot],
    queryFn: () =>
      getTrafficSummary({
        route_id: applied.route === ALL ? "" : applied.route,
        time_slot: applied.slot === ALL ? "" : applied.slot,
      }),
  });
  const error = queryError?.message || "";

  const rows = result?.data || [];
  const max = Math.max(1, ...rows.map((x) => x.max_speed_kmh || 0));

  const freeCount = rows.filter((r) => r.avg_speed_kmh >= 25).length;
  const slowCount = rows.filter((r) => r.avg_speed_kmh >= 15 && r.avg_speed_kmh < 25).length;
  const jamCount = rows.filter((r) => r.avg_speed_kmh < 15).length;
  const totalCount = Math.max(rows.length, 1);

  const visibleRows = statusFilter ? rows.filter((r) => speedCategory(r.avg_speed_kmh) === statusFilter) : rows;
  const toggleStatus = (cat) => setStatusFilter((prev) => (prev === cat ? null : cat));

  function exportCsv() {
    if (!visibleRows.length) return;
    const headers = ["Doan duong", "Tuyen", "Khung gio", "Tinh trang", "Toc do TB (km/h)", "Min", "Max", "Quan sat"];
    const lines = visibleRows.map((r) => [
      `"${String(r.segment_name || r.segment_id || "").replace(/"/g, '""')}"`,
      r.route_id || "",
      TIME_SLOT_LABEL[r.time_slot] || r.time_slot || "",
      speedStatus(r.avg_speed_kmh).label,
      r.avg_speed_kmh ?? "",
      r.min_speed_kmh ?? "",
      r.max_speed_kmh ?? "",
      r.observation_count ?? "",
    ]);
    const csv = "\uFEFF" + [headers.join(","), ...lines.map((l) => l.join(","))].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `traffic-${route}-${slot}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Giám sát mật độ · TP.HCM"
        title="Giao thông theo tuyến"
        description="Tổng hợp tốc độ lưu thông trung bình theo tuyến hành lang, đoạn đường và khung giờ."
        actions={
          <>
            <Button variant="outline" onClick={exportCsv} disabled={loading || visibleRows.length === 0}>
              <Download />
              Xuất CSV
            </Button>
            <Button variant="outline" onClick={() => refetch()} disabled={loading}>
              <RefreshCw className={loading ? "animate-spin" : ""} />
              Làm mới
            </Button>
          </>
        }
      />

      <Card className="bg-secondary border-transparent py-4 shadow-none">
        <CardContent className="flex flex-col gap-4 px-4 lg:flex-row lg:items-end lg:justify-between">
          <div className="flex flex-wrap items-end gap-4">
            <div className="grid gap-1.5">
              <Label className="text-xs font-medium">Mã tuyến</Label>
              <Select value={route} onValueChange={setRoute}>
                <SelectTrigger className="w-40" aria-label="Mã tuyến">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>Tất cả tuyến</SelectItem>
                  {ROUTE_OPTIONS.map((r) => (
                    <SelectItem key={r} value={r}>
                      Tuyến {r}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-1.5">
              <Label className="text-xs font-medium">Khung giờ</Label>
              <Select value={slot} onValueChange={setSlot}>
                <SelectTrigger className="w-48" aria-label="Khung giờ">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>Tất cả khung giờ</SelectItem>
                  {TIME_SLOT_OPTIONS.map(([v, l]) => (
                    <SelectItem key={v} value={v}>
                      {l}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <Button onClick={() => applyFilter()} disabled={loading}>
              {loading ? <Loader2 className="animate-spin" /> : <Filter />}
              Áp dụng lọc
            </Button>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-muted-foreground mr-1 text-xs">Lọc nhanh:</span>
            {[ALL, ...ROUTE_OPTIONS].map((r) => (
              <Button
                key={r}
                type="button"
                size="sm"
                variant={route === r ? "default" : "outline"}
                className="h-7 px-2.5 font-mono text-xs"
                onClick={() => {
                  setRoute(r);
                  applyFilter(r, slot);
                }}
              >
                {r === ALL ? "Tất cả" : r}
              </Button>
            ))}
          </div>
        </CardContent>
      </Card>

      <ErrorAlert title="Không tải được dữ liệu giao thông">{error}</ErrorAlert>

      {result?.is_simulated && (
        <div role="note" className="border-warning/40 bg-warning/10 rounded-xl border px-4 py-3 text-sm">
          <strong>Dữ liệu mô phỏng</strong>: {Math.round((result.simulated_ratio ?? 1) * 100)}% bản ghi tốc độ theo đoạn
          đường là số liệu mô phỏng, không phải đo giao thông thực tế.
        </div>
      )}

      {loading ? (
        <div className="grid gap-4 sm:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-28 rounded-xl" />
          ))}
          <Skeleton className="h-72 rounded-xl sm:col-span-3" />
        </div>
      ) : (
        !error && (
          <>
            <div className="grid gap-4 sm:grid-cols-3">
              <StatCard label="Số bản ghi tổng hợp" value={result?.total_records ?? 0} icon={Rows3} />
              <StatCard
                label="Nguồn dữ liệu"
                value={result?.source || "—"}
                icon={Database}
                valueClassName="text-base font-medium break-all"
              />
              <StatCard label="Số đoạn đường" value={new Set(rows.map((r) => r.segment_id)).size} icon={Gauge} />
            </div>

            {rows.length > 0 && (
              <Card className="py-4 shadow-xs">
                <CardContent className="space-y-3 px-5">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span className="font-semibold uppercase tracking-wide">
                      Phân bố tình trạng lưu thông (bấm để lọc)
                    </span>
                    <div className="flex flex-wrap gap-2 font-mono">
                      {[
                        { key: "free", label: "Thông thoáng", count: freeCount, dot: "bg-success" },
                        { key: "slow", label: "Chậm", count: slowCount, dot: "bg-warning" },
                        { key: "jam", label: "Ùn tắc", count: jamCount, dot: "bg-destructive" },
                      ].map((item) => (
                        <button
                          key={item.key}
                          type="button"
                          onClick={() => toggleStatus(item.key)}
                          className={cn(
                            "flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 transition-colors",
                            statusFilter === item.key
                              ? "border-primary bg-primary/10 text-foreground font-semibold"
                              : "border-transparent text-muted-foreground hover:bg-muted",
                          )}
                        >
                          <span className={cn("size-2 rounded-full", item.dot)} />
                          {item.label}: {item.count}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="bg-muted flex h-2.5 w-full overflow-hidden rounded-full">
                    <div className="bg-success h-full" style={{ width: `${(freeCount / totalCount) * 100}%` }} />
                    <div className="bg-warning h-full" style={{ width: `${(slowCount / totalCount) * 100}%` }} />
                    <div className="bg-destructive h-full" style={{ width: `${(jamCount / totalCount) * 100}%` }} />
                  </div>
                </CardContent>
              </Card>
            )}

            <Card className="shadow-xs">
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <CardTitle>Tốc độ theo đoạn đường ({visibleRows.length})</CardTitle>
                  {statusFilter && (
                    <Button size="sm" variant="ghost" className="text-xs" onClick={() => setStatusFilter(null)}>
                      Hiển thị tất cả
                    </Button>
                  )}
                </div>
                {result?.selection_reason && <CardDescription>{result.selection_reason}</CardDescription>}
              </CardHeader>
              <CardContent>
                {visibleRows.length === 0 ? (
                  <EmptyState icon={SearchX}>Không có dữ liệu phù hợp bộ lọc.</EmptyState>
                ) : (
                  <>
                    <Table stack>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Đoạn đường</TableHead>
                          <TableHead>Tuyến</TableHead>
                          <TableHead>Khung giờ</TableHead>
                          <TableHead>Tình trạng</TableHead>
                          <TableHead className="w-56">Tốc độ TB</TableHead>
                          <TableHead className="text-right">Min–Max</TableHead>
                          <TableHead className="text-right">Quan sát</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {(showAll ? visibleRows : visibleRows.slice(0, FIRST_ROWS)).map((r, i) => {
                          const st = speedStatus(r.avg_speed_kmh);
                          return (
                            <TableRow key={`${r.segment_id}-${r.time_slot}-${i}`}>
                              <TableCell className="font-medium">{r.segment_name || r.segment_id || "—"}</TableCell>
                              <TableCell data-label="Tuyến">
                                <Badge variant="outline" className="font-mono">
                                  {r.route_id}
                                </Badge>
                              </TableCell>
                              <TableCell data-label="Khung giờ" className="text-muted-foreground">
                                {TIME_SLOT_LABEL[r.time_slot] || r.time_slot || "—"}
                              </TableCell>
                              <TableCell data-label="Tình trạng">
                                <Badge variant={st.variant}>{st.label}</Badge>
                              </TableCell>
                              <TableCell data-label="Tốc độ TB">
                                <div className="flex items-center gap-3">
                                  <span className="w-20 font-mono text-xs font-semibold tabular-nums">
                                    {r.avg_speed_kmh} km/h
                                  </span>
                                  <div className="bg-muted h-2 min-w-16 flex-1 overflow-hidden rounded-full">
                                    <div
                                      className={`h-full rounded-full ${speedTone(r.avg_speed_kmh)}`}
                                      style={{ width: `${Math.min(100, (r.avg_speed_kmh / max) * 100)}%` }}
                                    />
                                  </div>
                                </div>
                              </TableCell>
                              <TableCell data-label="Min–Max" className="text-right font-mono text-xs tabular-nums">
                                {r.min_speed_kmh}–{r.max_speed_kmh}
                              </TableCell>
                              <TableCell data-label="Quan sát" className="text-right font-mono text-xs tabular-nums">
                                {r.observation_count}
                              </TableCell>
                            </TableRow>
                          );
                        })}
                      </TableBody>
                    </Table>
                    {visibleRows.length > FIRST_ROWS && (
                      <Button variant="outline" className="mt-3 w-full" onClick={() => setShowAll((v) => !v)}>
                        {showAll ? "Thu gọn" : `Xem thêm ${visibleRows.length - FIRST_ROWS} đoạn đường`}
                      </Button>
                    )}
                  </>
                )}
              </CardContent>
            </Card>
          </>
        )
      )}
    </div>
  );
}
