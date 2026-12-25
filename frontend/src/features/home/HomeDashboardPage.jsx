import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  BrainCircuit,
  CheckCircle2,
  Gauge,
  Plus,
  Route as RouteIcon,
  Truck,
  Waypoints,
} from "lucide-react";

import { useQuery } from "@tanstack/react-query";

import { listTrips } from "@/features/tracking/trackingApi";
import { getTrafficSummary } from "@/features/traffic/trafficApi";
import { getModelMetrics } from "@/features/analytics/modelApi";
import { getFleetMonitor } from "@/features/fleet/fleetApi";
import { ErrorAlert, MapFrame } from "@/shared/common";
import { buildFleetStops, lostGpsRoutes } from "@/shared/map/fleetView";
import { VEHICLE_STATUS_COLORS } from "@/shared/map/mapConfig";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/shared/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";
import { cn } from "@/shared/utils";

const OpenGisMap = lazy(() => import("@/shared/map/OpenGisMap"));

const TIME_SLOTS_ORDER = [
  { key: "sang_som", label: "Sáng sớm" },
  { key: "cao_diem_sang", label: "CĐ Sáng" },
  { key: "trua", label: "Trưa" },
  { key: "cao_diem_chieu", label: "CĐ Chiều" },
  { key: "toi", label: "Tối" },
  { key: "dem", label: "Đêm" },
];

const TRIP_STATUS_META = {
  IN_TRANSIT: { label: "Đang giao", dot: "bg-primary", badge: "default" },
  COMPLETED: { label: "Hoàn thành", dot: "bg-success", badge: "success" },
  DELIVERED: { label: "Đã giao", dot: "bg-success", badge: "success" },
  PLANNED: { label: "Chưa xuất phát", dot: "bg-warning", badge: "warning" },
  CANCELLED: { label: "Đã hủy", dot: "bg-muted-foreground", badge: "outline" },
};

const NO_DATA = "Chưa có dữ liệu";

const avgOf = (rows) =>
  rows.length ? rows.reduce((a, r) => a + (Number(r.avg_speed_kmh) || 0), 0) / rows.length : null;

function SmoothAreaChart({ points, onSelectSlot, simulated }) {
  const [hoverIdx, setHoverIdx] = useState(null);
  const w = 560;
  const h = 210;
  const padX = 28;
  const padY = 24;
  const innerW = w - padX * 2;
  const innerH = h - padY * 2;

  const maxVal = Math.max(45, ...points.map((p) => p.actual));
  const coords = points.map((p, i) => ({
    ...p,
    x: padX + (i / Math.max(points.length - 1, 1)) * innerW,
    yActual: padY + innerH - (p.actual / maxVal) * innerH,
  }));

  const buildSmoothPath = (pts, key) => {
    if (pts.length === 0) return "";
    if (pts.length === 1) return `M ${pts[0].x} ${pts[0][key]}`;
    let d = `M ${pts[0].x} ${pts[0][key]}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[i];
      const p1 = pts[i + 1];
      const cx = (p0.x + p1.x) / 2;
      d += ` C ${cx} ${p0[key]}, ${cx} ${p1[key]}, ${p1.x} ${p1[key]}`;
    }
    return d;
  };

  const linePath = buildSmoothPath(coords, "yActual");
  const areaPath = coords.length
    ? `${linePath} L ${coords[coords.length - 1].x} ${h - padY} L ${coords[0].x} ${h - padY} Z`
    : "";

  const active = hoverIdx != null ? coords[hoverIdx] : coords[coords.length - 1];

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-4">
          <span className="flex items-center gap-1.5 font-medium">
            <span className="bg-primary size-2.5 rounded-full" />
            {simulated ? "Tốc độ mô phỏng (km/h)" : "Tốc độ trung bình (km/h)"}
          </span>
        </div>
        {active && (
          <button
            type="button"
            onClick={() => onSelectSlot?.(active.key)}
            className="bg-muted hover:bg-accent rounded-md px-2.5 py-1 font-mono text-xs font-semibold transition-colors"
            title="Bấm để xem chi tiết khung giờ này"
          >
            {active.label}: {active.actual.toFixed(1)} km/h →
          </button>
        )}
      </div>

      <svg viewBox={`0 0 ${w} ${h}`} className="h-52 w-full">
        <defs>
          <linearGradient id="etaAreaGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--primary)" stopOpacity="0.28" />
            <stop offset="100%" stopColor="var(--primary)" stopOpacity="0.01" />
          </linearGradient>
        </defs>

        {[0.25, 0.5, 0.75, 1].map((t) => {
          const y = padY + innerH * (1 - t);
          return (
            <g key={t}>
              <line x1={padX} y1={y} x2={w - padX} y2={y} stroke="var(--border)" strokeDasharray="3 4" />
              <text x={0} y={y + 4} className="fill-muted-foreground font-mono text-[10px]">
                {Math.round(maxVal * t)}
              </text>
            </g>
          );
        })}

        <path d={areaPath} fill="url(#etaAreaGrad)" />
        <path d={linePath} fill="none" stroke="var(--primary)" strokeWidth="2.5" strokeLinecap="round" />

        {coords.map((pt, idx) => {
          const isHover = hoverIdx === idx;
          return (
            <g
              key={pt.key}
              className="cursor-pointer"
              onMouseEnter={() => setHoverIdx(idx)}
              onMouseLeave={() => setHoverIdx(null)}
              onClick={() => onSelectSlot?.(pt.key)}
            >
              <circle cx={pt.x} cy={pt.yActual} r={14} fill="transparent" />
              <circle
                cx={pt.x}
                cy={pt.yActual}
                r={isHover ? 6.5 : 4}
                fill={isHover ? "var(--primary)" : "var(--card)"}
                stroke="var(--primary)"
                strokeWidth="2.5"
              />
              <text
                x={pt.x}
                y={h - 4}
                textAnchor="middle"
                className={cn(
                  "font-sans text-[10px] transition-colors",
                  isHover ? "fill-primary font-semibold" : "fill-muted-foreground",
                )}
              >
                {pt.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function StatusDonut({ segments, total, activeStatus, onToggleStatus }) {
  const size = 148;
  const stroke = 18;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const safeTotal = Math.max(total, 1);

  const offsets = segments.reduce((acc, seg) => {
    const prev = acc.length ? acc[acc.length - 1].next : 0;
    const len = (seg.value / safeTotal) * circumference;
    acc.push({ statusKey: seg.statusKey, offset: prev, next: prev + len });
    return acc;
  }, []);

  return (
    <div className="flex w-full flex-col items-center gap-6 sm:flex-row">
      <div className="relative flex shrink-0 items-center justify-center" style={{ width: size, height: size }}>
        <svg width={size} height={size} className="-rotate-90">
          <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="var(--muted)" strokeWidth={stroke} />
          {segments.map((seg) => {
            const len = (seg.value / safeTotal) * circumference;
            const dashArray = `${len} ${circumference - len}`;
            const dashOffset = -offsets.find((o) => o.statusKey === seg.statusKey).offset;
            if (seg.value === 0) return null;
            const dimmed = activeStatus && activeStatus !== seg.statusKey;
            return (
              <circle
                key={seg.statusKey}
                cx={size / 2}
                cy={size / 2}
                r={radius}
                fill="none"
                stroke={seg.color}
                strokeWidth={stroke}
                strokeDasharray={dashArray}
                strokeDashoffset={dashOffset}
                strokeOpacity={dimmed ? 0.3 : 1}
                className="cursor-pointer transition-opacity"
                onClick={() => onToggleStatus(seg.statusKey)}
              />
            );
          })}
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
          <span className="text-muted-foreground text-[11px]">Tổng cộng</span>
          <span className="font-mono text-2xl font-bold tabular-nums">{total}</span>
          <span className="text-muted-foreground text-[10px]">chuyến</span>
        </div>
      </div>

      <div className="grid w-full flex-1 gap-2 text-sm">
        {segments.map((seg) => {
          const pct = total > 0 ? Math.round((seg.value / total) * 100) : 0;
          const isActive = activeStatus === seg.statusKey;
          return (
            <button
              key={seg.statusKey}
              type="button"
              onClick={() => onToggleStatus(seg.statusKey)}
              className={cn(
                "flex items-center justify-between gap-3 rounded-lg border px-2.5 py-1.5 text-left transition-colors",
                isActive ? "border-primary bg-primary/10" : "border-transparent hover:bg-muted/70",
              )}
            >
              <span className="flex items-center gap-2 text-xs font-medium">
                <span className="size-2.5 rounded-full" style={{ backgroundColor: seg.color }} />
                {seg.label}
              </span>
              <span className="font-mono text-xs tabular-nums">
                <span className="font-semibold">{seg.value}</span>{" "}
                <span className="text-muted-foreground">({pct}%)</span>
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

export default function HomeDashboardPage({ user, onNavigate, onOpenTrip, onOpenTraffic }) {
  const [statusFilter, setStatusFilter] = useState(null);
  const [trips, setTrips] = useState([]);
  const [tripsLoaded, setTripsLoaded] = useState(false);
  const [tripsError, setTripsError] = useState("");
  const [trafficRows, setTrafficRows] = useState([]);
  const [trafficSimulated, setTrafficSimulated] = useState(false);
  const [metrics, setMetrics] = useState(null);

  const loadTrips = useCallback(() => {
    setTripsError("");
    listTrips()
      .then((d) => {
        setTrips((Array.isArray(d) ? d : []).filter((t) => !t.is_simulation));
        setTripsLoaded(true);
      })
      .catch((e) => setTripsError(e.message));
  }, []);

  useEffect(() => {
    loadTrips();
    getTrafficSummary({})
      .then((d) => {
        setTrafficRows(d?.data || []);
        setTrafficSimulated(Boolean(d?.is_simulated));
      })
      .catch((e) => console.warn("Trang chủ: không tải được dữ liệu giao thông", e));
    getModelMetrics()
      .then((d) => setMetrics(d))
      .catch((e) => console.warn("Trang chủ: không tải được chỉ số mô hình", e));
  }, [loadTrips]);

  const tripStats = useMemo(() => {
    const inTransit = trips.filter((t) => t.status === "IN_TRANSIT").length;
    const completed = trips.filter((t) => t.status === "COMPLETED" || t.status === "DELIVERED").length;
    const planned = trips.filter((t) => t.status === "PLANNED").length;
    const cancelled = trips.filter((t) => t.status === "CANCELLED").length;
    const total = trips.length;
    const completionRate = total > cancelled ? Math.round((completed / (total - cancelled)) * 100) : 0;
    return { total, inTransit, completed, planned, cancelled, completionRate };
  }, [trips]);

  const filteredTrips = useMemo(() => {
    if (!statusFilter) return trips;
    if (statusFilter === "COMPLETED") {
      return trips.filter((t) => t.status === "COMPLETED" || t.status === "DELIVERED");
    }
    return trips.filter((t) => t.status === statusFilter);
  }, [trips, statusFilter]);

  const avgTrafficSpeed = useMemo(() => {
    const avg = avgOf(trafficRows);
    return avg == null ? null : avg.toFixed(1);
  }, [trafficRows]);

  const chartPoints = useMemo(
    () =>
      TIME_SLOTS_ORDER.map((slot) => ({
        ...slot,
        actual: avgOf(trafficRows.filter((r) => r.time_slot === slot.key)),
      })).filter((p) => p.actual != null),
    [trafficRows],
  );

  const corridorPerf = useMemo(() => {
    return ["R1", "R2", "R3"].map((routeId) => {
      const avg = avgOf(trafficRows.filter((r) => r.route_id === routeId));
      return avg == null
        ? { routeId, avg: null, pct: 0 }
        : { routeId, avg: Number(avg.toFixed(1)), pct: Math.min(100, Math.round((avg / 40) * 100)) };
    });
  }, [trafficRows]);

  const newModel = metrics?.metrics?.time_split?.overall?.rf_new_ratio;
  const donutSegments = [
    { statusKey: "IN_TRANSIT", label: "Đang giao", value: tripStats.inTransit, color: "var(--primary)" },
    { statusKey: "COMPLETED", label: "Hoàn thành", value: tripStats.completed, color: "var(--success)" },
    { statusKey: "PLANNED", label: "Chưa xuất phát", value: tripStats.planned, color: "var(--neutral)" },
    ...(tripStats.cancelled
      ? [{ statusKey: "CANCELLED", label: "Đã hủy", value: tripStats.cancelled, color: "var(--muted-foreground)" }]
      : []),
  ];

  const toggleStatusFilter = (key) => {
    setStatusFilter((prev) => (prev === key ? null : key));
  };

  const isManagerOrAdmin = user?.role === "manager" || user?.role === "admin";
  const { data: fleetRoutes = [] } = useQuery({
    queryKey: ["fleet-monitor"],
    queryFn: getFleetMonitor,
    enabled: isManagerOrAdmin,
    refetchInterval: isManagerOrAdmin ? 12000 : false,
  });

  const illustrativeFleetStops = useMemo(
    () => [
      { order_id: "Kho Trung tâm Q1", lat: 10.7732, lng: 106.6979, status: "COMPLETED" },
      { order_id: "Hub Bình Thạnh", lat: 10.7948, lng: 106.7219, status: "IN_TRANSIT" },
      { order_id: "Cảng Cát Lái", lat: 10.7589, lng: 106.7946, status: "PLANNED" },
      { order_id: "KCN Tân Bình", lat: 10.8185, lng: 106.6588, status: "IN_TRANSIT" },
    ],
    [],
  );
  const fleetStops = useMemo(
    () => (isManagerOrAdmin ? buildFleetStops(fleetRoutes) : illustrativeFleetStops),
    [isManagerOrAdmin, fleetRoutes, illustrativeFleetStops],
  );
  const fleetFitPoints = useMemo(() => {
    if (isManagerOrAdmin) {
      const pts = fleetRoutes.flatMap((r) => (r.stops || []).map((s) => [Number(s.lng), Number(s.lat)]));
      return pts.length ? pts : illustrativeFleetStops.map((s) => [s.lng, s.lat]);
    }
    return illustrativeFleetStops.map((s) => [s.lng, s.lat]);
  }, [isManagerOrAdmin, fleetRoutes, illustrativeFleetStops]);

  return (
    <div className="space-y-6">
      <ErrorAlert title="Chưa tải được danh sách chuyến" onRetry={loadTrips}>
        {tripsError}
      </ErrorAlert>
      <ErrorAlert title="Mất tín hiệu GPS">{lostGpsRoutes(fleetRoutes).join(" · ")}</ErrorAlert>
      <div className="flex flex-col gap-4 border-b pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
            Xin chào, {user?.fullName || "Điều phối viên"}
          </h1>
          <p className="text-muted-foreground text-sm">
            Tổng quan hiệu suất vận hành · {user?.company || "TP.HCM Control Tower"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <Button onClick={() => onNavigate("routes")}>
            <Plus className="size-4" />
            Lập tuyến mới
          </Button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card
          className="cursor-pointer gap-2 py-4 shadow-xs transition-all hover:border-primary/40 hover:shadow-sm"
          onClick={() => onNavigate("tracking")}
        >
          <CardHeader className="px-5">
            <CardDescription className="flex items-center justify-between text-xs font-medium">
              <span>Chuyến đang quản lý</span>
              <span className="bg-primary/10 text-primary flex size-8 items-center justify-center rounded-xl">
                <Truck className="size-4" />
              </span>
            </CardDescription>
            <CardTitle className="font-mono text-3xl font-bold tabular-nums">
              {tripsLoaded ? tripStats.total : "—"}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center gap-2 px-5 text-xs">
            {tripsLoaded ? (
              <>
                <span className="text-success font-semibold">↑ {tripStats.inTransit} đang chạy</span>
                <span className="text-muted-foreground">· {tripStats.planned} chờ</span>
              </>
            ) : (
              <span className="text-muted-foreground">{NO_DATA}</span>
            )}
          </CardContent>
        </Card>

        <Card
          className="cursor-pointer gap-2 py-4 shadow-xs transition-all hover:border-primary/40 hover:shadow-sm"
          onClick={() => toggleStatusFilter("COMPLETED")}
        >
          <CardHeader className="px-5">
            <CardDescription className="flex items-center justify-between text-xs font-medium">
              <span>Tỷ lệ hoàn thành</span>
              <span className="bg-success/12 text-success flex size-8 items-center justify-center rounded-xl">
                <CheckCircle2 className="size-4" />
              </span>
            </CardDescription>
            <CardTitle className="font-mono text-3xl font-bold tabular-nums">
              {tripsLoaded ? `${tripStats.completionRate}%` : "—"}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center gap-2 px-5 text-xs">
            {tripsLoaded ? (
              <>
                <span className="text-success font-semibold">↑ {tripStats.completed} chuyến</span>
                <span className="text-muted-foreground">đã giao xong</span>
              </>
            ) : (
              <span className="text-muted-foreground">{NO_DATA}</span>
            )}
          </CardContent>
        </Card>

        <Card
          className="cursor-pointer gap-2 py-4 shadow-xs transition-all hover:border-primary/40 hover:shadow-sm"
          onClick={() => onNavigate("traffic")}
        >
          <CardHeader className="px-5">
            <CardDescription className="flex items-center justify-between text-xs font-medium">
              <span>Tốc độ TB hành lang</span>
              <span className="bg-warning/15 text-warning flex size-8 items-center justify-center rounded-xl">
                <Gauge className="size-4" />
              </span>
            </CardDescription>
            <CardTitle className="font-mono text-3xl font-bold tabular-nums">
              {avgTrafficSpeed ?? "—"} <span className="text-muted-foreground text-base font-medium">km/h</span>
            </CardTitle>
          </CardHeader>
          <CardContent className="flex items-center gap-2 px-5 text-xs">
            <span className="text-muted-foreground">
              {trafficRows.length
                ? `${new Set(trafficRows.map((r) => r.segment_id)).size} đoạn đường${trafficSimulated ? " · dữ liệu mô phỏng" : ""}`
                : NO_DATA}
            </span>
          </CardContent>
        </Card>

        <Card
          className="cursor-pointer gap-2 py-4 shadow-xs transition-all hover:border-primary/40 hover:shadow-sm"
          onClick={() => onNavigate("evaluation")}
        >
          <CardHeader className="px-5">
            <CardDescription className="flex items-center justify-between text-xs font-medium">
              <span>Sai số mô hình (MAE)</span>
              <span className="bg-primary/10 text-primary flex size-8 items-center justify-center rounded-xl">
                <BrainCircuit className="size-4" />
              </span>
            </CardDescription>
            <CardTitle className="font-mono text-3xl font-bold tabular-nums">
              {newModel?.mae_min != null ? Number(newModel.mae_min).toFixed(2) : "—"}{" "}
              <span className="text-muted-foreground text-base font-medium">phút</span>
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap items-center gap-x-2 gap-y-1 px-5 text-xs">
            <span className="text-success font-semibold">
              {newModel?.within_10min_pct != null
                ? `${Number(newModel.within_10min_pct).toFixed(1)}% ≤ 10p`
                : "Random Forest"}
            </span>
            <span className="text-muted-foreground">· Mục tiêu ≤ 10p</span>
            <span className="text-muted-foreground w-full">
              Độ khớp với ước tính của nhà cung cấp bản đồ, chưa phải sai số so với thời gian đo thật
            </span>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-[1.45fr_1fr]">
        <Card className="shadow-xs">
          <CardHeader>
            <CardTitle>Tốc độ lưu thông theo khung giờ</CardTitle>
            <CardDescription>
              Bấm vào một điểm trên biểu đồ để xem chi tiết khung giờ đó
              {trafficSimulated && " · Dữ liệu mô phỏng"}
            </CardDescription>
            <CardAction>
              <Button variant="ghost" size="sm" className="text-xs" onClick={() => onNavigate("traffic")}>
                Chi tiết <ArrowUpRight className="size-3.5" />
              </Button>
            </CardAction>
          </CardHeader>
          <CardContent>
            {chartPoints.length ? (
              <SmoothAreaChart
                points={chartPoints}
                simulated={trafficSimulated}
                onSelectSlot={(slotKey) => onOpenTraffic?.({ route: "all", slot: slotKey })}
              />
            ) : (
              <p className="text-muted-foreground py-10 text-center text-sm">{NO_DATA}</p>
            )}
          </CardContent>
        </Card>

        <Card className="shadow-xs">
          <CardHeader>
            <CardTitle>Phân bố trạng thái chuyến</CardTitle>
            <CardDescription>Bấm vào từng trạng thái để lọc bảng chuyến bên dưới</CardDescription>
            {statusFilter && (
              <CardAction>
                <Button variant="ghost" size="sm" className="text-xs" onClick={() => setStatusFilter(null)}>
                  Bỏ lọc
                </Button>
              </CardAction>
            )}
          </CardHeader>
          <CardContent className="flex flex-1 items-center">
            <StatusDonut
              segments={donutSegments}
              total={tripStats.total}
              activeStatus={statusFilter}
              onToggleStatus={toggleStatusFilter}
            />
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-[1.45fr_1fr]">
        <Card className="shadow-xs">
          <CardHeader>
            <CardTitle>
              Chuyến giao gần đây
              {statusFilter && (
                <Badge variant="secondary" className="ml-2 font-normal">
                  Đang lọc: {TRIP_STATUS_META[statusFilter]?.label || statusFilter}
                </Badge>
              )}
            </CardTitle>
            <CardDescription>Bấm vào một chuyến để mở bản đồ theo dõi GPS trực tiếp</CardDescription>
            <CardAction>
              <Button variant="ghost" size="sm" className="text-xs" onClick={() => onNavigate("tracking")}>
                Xem tất cả <ArrowRight className="size-3.5" />
              </Button>
            </CardAction>
          </CardHeader>
          <CardContent>
            {filteredTrips.length === 0 ? (
              <div className="text-muted-foreground flex flex-col items-center gap-3 rounded-xl border border-dashed py-8 text-center text-sm">
                <p>
                  {statusFilter
                    ? "Không có chuyến nào thuộc trạng thái đang lọc."
                    : tripsLoaded
                      ? "Chưa có chuyến nào trong hệ thống."
                      : tripsError
                        ? NO_DATA
                        : "Đang tải danh sách chuyến…"}
                </p>
                {statusFilter ? (
                  <Button size="sm" variant="outline" onClick={() => setStatusFilter(null)}>
                    Hiển thị tất cả chuyến
                  </Button>
                ) : (
                  tripsLoaded && (
                    <Button size="sm" onClick={() => onNavigate("multistop")}>
                      Tạo chuyến từ Giao nhiều điểm
                    </Button>
                  )
                )}
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Mã chuyến</TableHead>
                    <TableHead>Trạng thái</TableHead>
                    <TableHead className="text-right">Tiến độ</TableHead>
                    <TableHead className="text-right">Thao tác</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredTrips.slice(0, 5).map((t) => {
                    const meta = TRIP_STATUS_META[t.status] || {
                      label: t.status,
                      dot: "bg-muted-foreground",
                      badge: "outline",
                    };
                    return (
                      <TableRow key={t.trip_id} className="cursor-pointer" onClick={() => onOpenTrip(t.trip_id)}>
                        <TableCell className="font-mono text-xs font-semibold">{t.trip_id}</TableCell>
                        <TableCell>
                          <Badge variant={meta.badge} className="gap-1.5">
                            <span className={cn("size-1.5 rounded-full", meta.dot)} />
                            {meta.label}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-right font-mono text-xs tabular-nums">
                          {t.stops_completed}/{t.stops_total} điểm
                        </TableCell>
                        <TableCell className="text-right">
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            className="h-7 text-xs"
                            onClick={(e) => {
                              e.stopPropagation();
                              onOpenTrip(t.trip_id);
                            }}
                          >
                            Theo dõi
                          </Button>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card className="shadow-xs">
            <CardHeader>
              <CardTitle>Hiệu suất tuyến hành lang</CardTitle>
              <CardDescription>Bấm vào từng tuyến để xem chi tiết mật độ giao thông</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {corridorPerf.map((c) => (
                <button
                  key={c.routeId}
                  type="button"
                  onClick={() => onOpenTraffic?.({ route: c.routeId, slot: "all" })}
                  className="hover:bg-accent/70 w-full space-y-1.5 rounded-xl border border-transparent p-2 text-left transition-colors hover:border-border"
                >
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-mono font-semibold">Tuyến {c.routeId}</span>
                    <span className="text-muted-foreground font-mono tabular-nums">
                      {c.avg == null ? NO_DATA : `${c.avg} km/h`} →
                    </span>
                  </div>
                  <div className="bg-muted h-2 overflow-hidden rounded-full">
                    <div className="bg-primary h-full rounded-full" style={{ width: `${c.pct}%` }} />
                  </div>
                </button>
              ))}
            </CardContent>
          </Card>

          <Card className="shadow-xs">
            <CardHeader>
              <CardTitle>Công cụ điều phối nhanh</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-2.5">
              <button
                type="button"
                onClick={() => onNavigate("routes")}
                className="hover:bg-accent flex items-center justify-between rounded-xl border p-3 text-left transition-colors"
              >
                <div className="flex items-center gap-3">
                  <span className="bg-primary/10 text-primary flex size-9 items-center justify-center rounded-lg">
                    <RouteIcon className="size-4" />
                  </span>
                  <div>
                    <p className="text-sm font-semibold">So sánh tuyến &amp; ETA</p>
                    <p className="text-muted-foreground text-xs">OSRM + Random Forest</p>
                  </div>
                </div>
                <ArrowRight className="text-muted-foreground size-4" />
              </button>

              <button
                type="button"
                onClick={() => onNavigate("multistop")}
                className="hover:bg-accent flex items-center justify-between rounded-xl border p-3 text-left transition-colors"
              >
                <div className="flex items-center gap-3">
                  <span className="bg-success/12 text-success flex size-9 items-center justify-center rounded-lg">
                    <Waypoints className="size-4" />
                  </span>
                  <div>
                    <p className="text-sm font-semibold">Tối ưu giao nhiều điểm</p>
                    <p className="text-muted-foreground text-xs">Sắp xếp thứ tự VRP</p>
                  </div>
                </div>
                <ArrowRight className="text-muted-foreground size-4" />
              </button>
            </CardContent>
          </Card>
        </div>
      </div>

      <Card className="shadow-xs">
        <CardHeader>
          <CardTitle>{isManagerOrAdmin ? "Bản đồ tổng quan đội xe" : "Bản đồ tổng quan mạng lưới TP.HCM"}</CardTitle>
          <CardDescription>
            {isManagerOrAdmin
              ? `${fleetRoutes.length} tuyến đang chạy/chờ xuất phát · vị trí GPS cập nhật mỗi 12 giây`
              : "Bản đồ minh hoạ: các điểm mẫu, không phải dữ liệu vận hành thật"}
          </CardDescription>
          <CardAction>
            <Button variant="outline" size="sm" onClick={() => onNavigate("tracking")}>
              Mở Theo dõi GPS <ArrowRight className="size-3.5" />
            </Button>
          </CardAction>
        </CardHeader>
        <CardContent>
          <MapFrame className="h-[320px]">
            <Suspense
              fallback={
                <div className="text-muted-foreground flex h-full items-center justify-center text-xs">
                  Đang tải bản đồ…
                </div>
              }
            >
              <OpenGisMap
                stops={fleetStops}
                fitPoints={fleetFitPoints}
                routes={isManagerOrAdmin ? fleetRoutes : null}
              />
            </Suspense>
          </MapFrame>
          {isManagerOrAdmin && (
            <div className="text-muted-foreground mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-xs">
              {Object.values(VEHICLE_STATUS_COLORS).map((v) => (
                <span key={v.label} className="flex items-center gap-1.5">
                  <span className="size-2.5 rounded-full" style={{ backgroundColor: v.color }} /> {v.label}
                </span>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
