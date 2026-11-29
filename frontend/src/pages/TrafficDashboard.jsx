import React, { useEffect, useState } from "react";
import { Database, Filter, Gauge, Loader2, RefreshCw, Rows3, SearchX } from "lucide-react";

import { getTrafficSummary } from "../services/trafficApi";
import { EmptyState, ErrorAlert, PageHeader, StatCard } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

// Giá trị khớp với data/traffic_observations.csv mà API /traffic/summary đọc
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
// Radix Select không cho giá trị rỗng, nên dùng "all" cho "Tất cả"
const ALL = "all";

function speedTone(speed) {
  if (speed < 15) return "bg-destructive";
  if (speed < 25) return "bg-warning";
  return "bg-success";
}

export default function TrafficDashboard() {
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [route, setRoute] = useState(ALL);
  const [slot, setSlot] = useState(ALL);

  async function load() {
    setLoading(true);
    setError("");
    try {
      setResult(
        await getTrafficSummary({
          route_id: route === ALL ? "" : route,
          time_slot: slot === ALL ? "" : slot,
        })
      );
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  const rows = result?.data || [];
  const max = Math.max(1, ...rows.map((x) => x.max_speed_kmh || 0));

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Tuần 3 · Dữ liệu"
        title="Giao thông theo tuyến"
        description="Tổng hợp tốc độ giao thông theo tuyến, đoạn đường và khung giờ."
        actions={
          <Button variant="outline" onClick={load} disabled={loading}>
            <RefreshCw className={loading ? "animate-spin" : ""} />
            Làm mới
          </Button>
        }
      />

      <Card className="py-4">
        <CardContent className="flex flex-col gap-4 px-4 sm:flex-row sm:items-end">
          <div className="grid gap-2">
            <Label>Mã tuyến</Label>
            <Select value={route} onValueChange={setRoute}>
              <SelectTrigger className="w-full sm:w-44" aria-label="Mã tuyến">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>Tất cả tuyến</SelectItem>
                {ROUTE_OPTIONS.map((r) => (
                  <SelectItem key={r} value={r}>
                    {r}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="grid gap-2">
            <Label>Khung giờ</Label>
            <Select value={slot} onValueChange={setSlot}>
              <SelectTrigger className="w-full sm:w-52" aria-label="Khung giờ">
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
          <Button onClick={load} disabled={loading}>
            {loading ? <Loader2 className="animate-spin" /> : <Filter />}
            Áp dụng lọc
          </Button>
        </CardContent>
      </Card>

      <ErrorAlert title="Không tải được dữ liệu giao thông">{error}</ErrorAlert>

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
              <StatCard label="Số đoạn đường" value={rows.length} icon={Gauge} />
            </div>

            <Card>
              <CardHeader>
                <CardTitle>Tốc độ theo đoạn đường</CardTitle>
                {result?.selection_reason && <CardDescription>{result.selection_reason}</CardDescription>}
              </CardHeader>
              <CardContent>
                {rows.length === 0 ? (
                  <EmptyState icon={SearchX}>Không có dữ liệu phù hợp bộ lọc.</EmptyState>
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Đoạn đường</TableHead>
                        <TableHead>Tuyến</TableHead>
                        <TableHead>Khung giờ</TableHead>
                        <TableHead className="w-56">Tốc độ TB</TableHead>
                        <TableHead className="text-right">Min–Max</TableHead>
                        <TableHead className="text-right">Số quan sát</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {rows.map((r, i) => (
                        <TableRow key={`${r.segment_id}-${r.time_slot}-${i}`}>
                          <TableCell className="font-medium">{r.segment_name || r.segment_id || "—"}</TableCell>
                          <TableCell>
                            <Badge variant="outline">{r.route_id}</Badge>
                          </TableCell>
                          <TableCell className="text-muted-foreground">
                            {TIME_SLOT_LABEL[r.time_slot] || r.time_slot || "—"}
                          </TableCell>
                          <TableCell>
                            <div className="flex items-center gap-3">
                              <span className="w-20 font-semibold tabular-nums">{r.avg_speed_kmh} km/h</span>
                              <div className="bg-muted h-2 flex-1 overflow-hidden rounded-full">
                                <div
                                  className={`h-full rounded-full ${speedTone(r.avg_speed_kmh)}`}
                                  style={{ width: `${Math.min(100, (r.avg_speed_kmh / max) * 100)}%` }}
                                />
                              </div>
                            </div>
                          </TableCell>
                          <TableCell className="text-right tabular-nums">
                            {r.min_speed_kmh}–{r.max_speed_kmh}
                          </TableCell>
                          <TableCell className="text-right tabular-nums">{r.observation_count}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </CardContent>
            </Card>
          </>
        )
      )}
    </div>
  );
}
