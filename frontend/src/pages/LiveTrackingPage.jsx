import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSelector } from "react-redux";
import {
  AlertTriangle,
  BrainCircuit,
  CheckCircle2,
  CircleDot,
  Clock3,
  Loader2,
  MapPin,
  Navigation,
  Play,
  RefreshCw,
  RotateCcw,
  Route as RouteIcon,
  Send,
  Square,
  Trash2,
  Truck,
  Wifi,
  WifiOff,
} from "lucide-react";

import {
  deleteTrip,
  getTripReplay,
  getTripStatus,
  ingestGps,
  listTrips,
  resetTrip,
  tripStatusWsUrl,
} from "../services/trackingApi";
import LiveVehicleMap from "../components/LiveVehicleMap";
import { ErrorAlert, Field, MapInfoBar, PageHeader, StatCard, SuccessAlert } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

const WS_RETRY_DELAY_MS = 3000;

const TRIP_STATUS = {
  PLANNED: "Chưa xuất phát",
  IN_TRANSIT: "Đang giao",
  COMPLETED: "Đã hoàn thành",
  DELIVERED: "Đã giao",
};

// Nguồn ETA từ backend (realtime_eta_service.py)
const ETA_SOURCE = {
  ML_ROUTE_ETA: { label: "Dự báo ML", variant: "success" },
  OSRM_NO_ML: { label: "Ước tính OSRM", variant: "warning" },
  FALLBACK_HAVERSINE: { label: "Ước lượng đường chim bay", variant: "warning" },
};

// Giá trị delay_risk từ backend (realtime_eta_service.py)
const RISK = {
  on_time: { label: "Đúng giờ", className: "text-success", tone: "success", card: "" },
  at_risk: {
    label: "Có nguy cơ trễ",
    className: "text-warning",
    tone: "warning",
    card: "border-warning/60 bg-warning/10",
  },
  late: {
    label: "Trễ",
    className: "text-destructive",
    tone: "destructive",
    card: "border-destructive/60 bg-destructive/10",
  },
};

// Phát lại: mỗi điểm GPS mô phỏng gửi cách nhau bao lâu (thời gian thật)
const REPLAY_INTERVAL_MS = { Chậm: 1500, Vừa: 800, Nhanh: 300 };
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
// Giờ hiển thị theo múi giờ Việt Nam thay vì chuỗi ISO UTC thô
function fmtVN(iso) {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "Chưa có";
  return d.toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false });
}

export default function LiveTrackingPage({ openTripId, onReroute }) {
  const [tripId, setTripId] = useState(openTripId || "TRIP_101");
  const [replay, setReplay] = useState(null); // { done, total } khi đang phát lại
  const [replaySpeed, setReplaySpeed] = useState("Vừa");
  const stopReplay = useRef(false);
  const [lat, setLat] = useState("10.7760");
  const [lng, setLng] = useState("106.7062");
  const [speed, setSpeed] = useState("28");
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(false);
  const [lastAction, setLastAction] = useState("");
  const [pingLog, setPingLog] = useState([]);
  const [wsConnected, setWsConnected] = useState(false);
  const queryClient = useQueryClient();
  const user = useSelector((state) => state.auth.user);
  const canManageTrip = user?.role === "staff" || user?.role === "admin";

  // Server Cache: trạng thái chuyến đi. WebSocket (bên dưới) đẩy cập nhật gần như tức thời;
  // poll 10s chỉ là phương án dự phòng khi WS chưa kết nối được (mạng chặn WS, backend cũ...).
  const {
    data: status,
    error: statusQueryError,
    refetch: refresh,
  } = useQuery({
    queryKey: ["trip-status", tripId],
    queryFn: () => getTripStatus(tripId),
    refetchInterval: wsConnected ? false : 10000,
  });
  const error = actionError || statusQueryError?.message || "";

  // Danh sách chuyến đã lưu, dùng cho gợi ý autocomplete ở ô nhập mã chuyến.
  const { data: savedTrips = [], refetch: refetchTrips } = useQuery({
    queryKey: ["trips"],
    queryFn: listTrips,
  });

  // Realtime: giữ 1 kết nối WebSocket cho tripId hiện tại, ghi thẳng dữ liệu nhận được vào
  // Server Cache (React Query) của "trip-status" — các component dưới UI không cần biết có WS hay không.
  useEffect(() => {
    if (!tripId) return undefined;
    let active = true;
    let socket;
    let retryTimer;

    function connect() {
      socket = new WebSocket(tripStatusWsUrl(tripId));
      socket.onopen = () => {
        if (active) setWsConnected(true);
      };
      socket.onmessage = (event) => {
        if (!active) return;
        try {
          const data = JSON.parse(event.data);
          if (data.error) return; // chuyến không tồn tại/đã bị xoá -> để poll xử lý hiển thị lỗi
          queryClient.setQueryData(["trip-status", tripId], data);
        } catch {
          // bỏ qua message không parse được
        }
      };
      const onDrop = () => {
        if (!active) return;
        setWsConnected(false);
        retryTimer = setTimeout(connect, WS_RETRY_DELAY_MS);
      };
      socket.onclose = onDrop;
      socket.onerror = () => socket.close();
    }
    connect();

    return () => {
      active = false;
      clearTimeout(retryTimer);
      socket?.close();
    };
  }, [tripId, queryClient]);

  useEffect(() => {
    if (status?.last_known_location) {
      setLat(String(status.last_known_location.lat));
      setLng(String(status.last_known_location.lng));
    }
  }, [status]);

  async function resetTripNow() {
    if (!window.confirm(`Đặt lại chuyến ${tripId} về lúc xuất phát? Tiến độ giao hiện tại sẽ mất.`)) return;
    setBusy(true);
    setActionError("");
    try {
      await resetTrip(tripId);
      setLastAction(`Đã đặt lại chuyến ${tripId} về lúc xuất phát.`);
      await refresh();
    } catch (e) {
      setActionError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function deleteTripNow() {
    if (!window.confirm(`Xoá hẳn chuyến ${tripId}? Không thể hoàn tác.`)) return;
    setBusy(true);
    setActionError("");
    try {
      await deleteTrip(tripId);
      setLastAction(`Đã xoá chuyến ${tripId}.`);
      queryClient.removeQueries({ queryKey: ["trip-status", tripId] });
      await refetchTrips();
    } catch (e) {
      setActionError(e.message);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    return () => {
      stopReplay.current = true; // rời trang thì dừng phát lại
    };
  }, []);

  // Phát lại chuyến: đặt lại chuyến, lấy điểm dọc đường dự kiến và gửi lần lượt vào /gps/ingest.
  async function startReplay() {
    setActionError("");
    setLastAction("");
    stopReplay.current = false;
    try {
      await resetTrip(tripId);
      const { points } = await getTripReplay(tripId);
      if (!points.length) throw new Error("Chuyến chưa có đường dự kiến để phát lại.");
      const speedKmh = Math.min(
        200,
        Math.max(Number(speed) || 25, 5)
      );

      const intervalsMs = points.map((p) =>
        Math.max(
          Math.ceil((p.distance_m / (speedKmh / 3.6)) * 1000),
          1000
        )
      );

      let simTime =
        Date.now() - intervalsMs.reduce((total, ms) => total + ms, 0);
      setReplay({ done: 0, total: points.length });
      for (let i = 0; i < points.length && !stopReplay.current; i += 1) {
        const p = points[i];
        simTime += intervalsMs[i];
        const data = await ingestGps({
          trip_id: tripId,
          device_id: status?.vehicle_id || "TRUCK_01",
          lat: p.lat,
          lng: p.lng,
          speed_kmh: speedKmh,
          timestamp: new Date(simTime).toISOString(),
        });
        setLastAction(`[Mô phỏng] ${data.message}`);
        setReplay({ done: i + 1, total: points.length });
        await refresh();
        await sleep(REPLAY_INTERVAL_MS[replaySpeed]);
      }
    } catch (e) {
      setActionError(e.message);
    } finally {
      setReplay(null);
    }
  }

  async function sendGps(e) {
    e.preventDefault();
    setBusy(true);
    setActionError("");
    try {
      const data = await ingestGps({
        trip_id: tripId,
        device_id: status?.vehicle_id || "TRUCK_01",
        lat: Number(lat),
        lng: Number(lng),
        speed_kmh: Number(speed),
        timestamp: new Date(Math.max(Date.now(), (Date.parse(status?.last_timestamp || "") || 0) + 1000)).toISOString(),
      });
      setLastAction(data.message);
      setPingLog((prev) => [
        {
          id: Date.now(),
          time: new Date().toLocaleTimeString("vi-VN"),
          lat: Number(lat).toFixed(4),
          lng: Number(lng).toFixed(4),
          speed: Number(speed),
          eta: data.updated_eta_min,
          risk: data.delay_risk,
        },
        ...prev.slice(0, 4),
      ]);
      await refresh();
    } catch (e) {
      setActionError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function simulateTrafficJam() {
    setSpeed("8");
    setBusy(true);
    setActionError("");
    try {
      const data = await ingestGps({
        trip_id: tripId,
        device_id: status?.vehicle_id || "TRUCK_01",
        lat: Number(lat),
        lng: Number(lng),
        speed_kmh: 8,
        timestamp: new Date(Math.max(Date.now(), (Date.parse(status?.last_timestamp || "") || 0) + 1000)).toISOString(),
      });
      setLastAction(`[Giả lập kẹt xe 8 km/h] ${data.message}`);
      setPingLog((prev) => [
        {
          id: Date.now(),
          time: new Date().toLocaleTimeString("vi-VN"),
          lat: Number(lat).toFixed(4),
          lng: Number(lng).toFixed(4),
          speed: 8,
          eta: data.updated_eta_min,
          risk: data.delay_risk,
        },
        ...prev.slice(0, 4),
      ]);
      await refresh();
    } catch (e) {
      setActionError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const risk = (status?.delay_risk || "").toLowerCase();
  const completed = status?.completed_stops || [];
  const remaining = status?.remaining_stops || [];
  const totalStops = completed.length + remaining.length;
  const progressPct = totalStops > 0 ? Math.round((completed.length / totalStops) * 100) : 0;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Trung tâm điều hành · Realtime"
        title="Theo dõi chuyến giao"
        description="Giám sát vị trí phương tiện, tiến độ giao hàng và cảnh báo rủi ro trễ theo thời gian thực."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={refresh} disabled={busy}>
              <RefreshCw />
              Làm mới trạng thái
            </Button>
            <Button variant="outline" onClick={resetTripNow} disabled={busy || !status || !!replay}>
              <RotateCcw />
              Đặt lại chuyến
            </Button>
            {canManageTrip && (
              <Button
                variant="outline"
                onClick={deleteTripNow}
                disabled={busy || !status || !!replay}
                className="border-destructive/40 text-destructive hover:bg-destructive/10"
              >
                <Trash2 />
                Xoá chuyến
              </Button>
            )}
          </div>
        }
      />

      <Card className="py-4 shadow-xs">
        <CardContent className="flex flex-col gap-3 px-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="flex flex-wrap items-end gap-3">
            <div className="grid gap-1.5">
              <Label htmlFor="trip-id" className="text-xs font-medium">
                Mã chuyến đi
              </Label>
              <Input
                id="trip-id"
                className="font-mono sm:w-56"
                value={tripId}
                list="saved-trips"
                disabled={!!replay}
                onChange={(e) => setTripId(e.target.value)}
                onFocus={() => refetchTrips()}
                placeholder="TRIP_101"
              />
              <datalist id="saved-trips">
                {savedTrips.map((t) => (
                  <option key={t.trip_id} value={t.trip_id}>
                    {`${TRIP_STATUS[t.status] || t.status} · ${t.stops_completed}/${t.stops_total} điểm`}
                  </option>
                ))}
              </datalist>
            </div>
            {status?.vehicle_id && (
              <Badge variant="outline" className="h-9 gap-1.5 px-3 font-mono text-xs">
                <Truck className="text-primary size-3.5" />
                {status.vehicle_id}
              </Badge>
            )}
          </div>

          <span className="text-muted-foreground flex items-center gap-2 text-xs sm:text-sm">
            {wsConnected ? (
              <>
                <span className="relative flex size-2">
                  <span className="bg-success absolute inline-flex size-full animate-ping rounded-full opacity-75" />
                  <span className="bg-success relative inline-flex size-2 rounded-full" />
                </span>
                <Wifi className="text-success size-3.5" />
                Theo dõi realtime (WebSocket)
              </>
            ) : (
              <>
                <WifiOff className="text-warning size-3.5" />
                Mất kết nối realtime — tự cập nhật mỗi 10 giây (dự phòng)
              </>
            )}
          </span>
        </CardContent>
        {savedTrips.length > 0 && (
          <CardContent className="flex flex-wrap items-center gap-1.5 border-t px-4 pt-3">
            <span className="text-muted-foreground mr-1 text-xs">Chọn nhanh chuyến:</span>
            {savedTrips.slice(0, 6).map((t) => (
              <Button
                key={t.trip_id}
                type="button"
                size="sm"
                variant={tripId === t.trip_id ? "default" : "outline"}
                disabled={!!replay}
                onClick={() => setTripId(t.trip_id)}
                className="h-7 px-2.5 font-mono text-xs"
              >
                {t.trip_id}
              </Button>
            ))}
          </CardContent>
        )}
      </Card>

      <ErrorAlert title="Không lấy được trạng thái chuyến">{error}</ErrorAlert>

      {status && (risk === "at_risk" || risk === "late") && status.last_known_location && (
        <div
          className={cn(
            "flex flex-col gap-3 rounded-xl border p-4 sm:flex-row sm:items-center sm:justify-between",
            risk === "late"
              ? "border-destructive/40 bg-destructive/10 text-destructive"
              : "border-warning/40 bg-warning/10 text-warning",
          )}
        >
          <div className="flex items-start gap-3">
            <AlertTriangle className="mt-0.5 size-5 shrink-0" />
            <div className="space-y-0.5 text-sm">
              <p className="font-semibold">
                {risk === "late" ? "Cảnh báo trễ hạn giao hàng" : "Cảnh báo có nguy cơ trễ hạn"}
              </p>
              <p className="text-foreground/80 text-xs">
                Bạn có thể tìm tuyến đường thay thế từ vị trí hiện tại của xe tới điểm giao tiếp theo (
                {status.current_next_stop || "điểm kế"}).
              </p>
            </div>
          </div>
          <Button
            type="button"
            size="sm"
            variant={risk === "late" ? "destructive" : "default"}
            onClick={() => {
              const nextStopObj = (status.stops || []).find((s) => s.order_id === status.current_next_stop);
              onReroute?.({
                origin: {
                  name: `Vị trí xe ${status.vehicle_id || ""}`.trim(),
                  lat: Number(status.last_known_location.lat),
                  lng: Number(status.last_known_location.lng),
                },
                destination: nextStopObj
                  ? {
                      name: nextStopObj.order_id,
                      lat: Number(nextStopObj.lat),
                      lng: Number(nextStopObj.lng),
                    }
                  : null,
              });
            }}
          >
            <RouteIcon className="size-4" />
            Tìm tuyến thay thế
          </Button>
        </div>
      )}

      {status && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Trạng thái"
              value={TRIP_STATUS[status.status] || status.status}
              hint={TRIP_STATUS[status.status] ? status.status : undefined}
              icon={CircleDot}
              valueClassName="text-lg"
            />
            <StatCard
              label="ETA tới điểm tiếp theo"
              value={`${status.updated_eta_min} phút`}
              hint={
                status.eta_to_last_stop_min != null ? `Tới điểm cuối: ${status.eta_to_last_stop_min} phút` : undefined
              }
              icon={Clock3}
            />
            <StatCard
              label="Quãng đường tiếp theo"
              value={`${status.remaining_distance_km} km`}
              hint={
                status.remaining_total_distance_km != null
                  ? `Còn lại tổng cộng: ${status.remaining_total_distance_km} km`
                  : undefined
              }
              icon={RouteIcon}
            />
            <StatCard
              label="Rủi ro trễ"
              value={RISK[risk]?.label || status.delay_risk}
              icon={AlertTriangle}
              tone={RISK[risk]?.tone || "default"}
              valueClassName={cn("text-lg", RISK[risk]?.className)}
              className={RISK[risk]?.card}
            />
          </div>

          <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
            <Card className="shadow-xs">
              <CardHeader>
                <CardTitle>Bản đồ vị trí phương tiện</CardTitle>
                <CardDescription className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs">
                    Xe {status.vehicle_id} · Cập nhật: {fmtVN(status.last_timestamp)}
                  </span>
                  {ETA_SOURCE[status.eta_source] && (
                    <Badge variant={ETA_SOURCE[status.eta_source].variant}>
                      <BrainCircuit />
                      ETA: {ETA_SOURCE[status.eta_source].label}
                    </Badge>
                  )}
                  {status.eta_explanation && (
                    <Badge
                      variant={
                        status.eta_explanation.confidence === "high"
                          ? "success"
                          : status.eta_explanation.confidence === "medium"
                            ? "warning"
                            : "destructive"
                      }
                      title={(status.eta_explanation.factors || []).join(" · ")}
                    >
                      Độ tin cậy: {status.eta_explanation.confidence}
                      {status.eta_explanation.uncertainty_min != null
                        ? ` (±${status.eta_explanation.uncertainty_min} phút)`
                        : ""}
                    </Badge>
                  )}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="relative">
                  <LiveVehicleMap
                    location={status.last_known_location}
                    stops={status.stops || []}
                    nextStopId={status.current_next_stop}
                    delayRisk={status.delay_risk}
                    lastTimestamp={status.last_timestamp}
                    remainingGeometry={status.remaining_geometry}
                    plannedGeometry={status.planned_geometry}
                  />
                  <MapInfoBar
                    items={[
                      { label: "Xe", value: status.vehicle_id || "—", icon: Navigation },
                      { label: "ETA tiếp theo", value: `${status.updated_eta_min} phút`, icon: Clock3 },
                      { label: "Rủi ro trễ", value: RISK[risk]?.label || status.delay_risk, icon: AlertTriangle },
                    ]}
                  />
                </div>
                <div className="text-muted-foreground mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-xs">
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-[#0f172a]" /> Xe
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-[#2563eb]" /> Đang thực hiện
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-[#eab308]" /> Nguy cơ trễ
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-[#dc2626]" /> Trễ hạn
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-[#6b7280]" /> Chưa giao
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-[#16a34a]" /> Đã giao
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="h-1 w-4 rounded-full bg-[#1d4ed8]" /> Đường còn lại
                  </span>
                  {status.planned_geometry && (
                    <span className="flex items-center gap-1.5">
                      <span className="h-0 w-4 border-t-2 border-dashed border-[#71717a]" /> Đường dự kiến
                    </span>
                  )}
                </div>
                {!status.remaining_geometry && (
                  <p className="text-muted-foreground mt-2 text-xs">
                    Gửi một tín hiệu GPS hoặc bấm “Phát lại chuyến” để tính đường còn lại và ETA mới.
                  </p>
                )}
              </CardContent>
            </Card>

            <Card className="shadow-xs">
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <CardTitle>Tiến độ giao hàng</CardTitle>
                  <Badge variant="secondary" className="font-mono">
                    {progressPct}%
                  </Badge>
                </div>
                <CardDescription>
                  Đã giao {completed.length}/{totalStops} điểm
                </CardDescription>
                <div className="bg-muted mt-2 h-2 w-full overflow-hidden rounded-full">
                  <div
                    className="bg-success h-full rounded-full transition-all duration-300"
                    style={{ width: `${progressPct}%` }}
                  />
                </div>
              </CardHeader>
              <CardContent className="grid gap-5 text-sm">
                <div className="bg-primary/8 border-primary/25 rounded-xl border p-3.5">
                  <p className="text-muted-foreground flex items-center gap-1.5 text-xs font-medium">
                    <Navigation className="text-primary size-3.5" /> Điểm giao tiếp theo
                  </p>
                  <p className="text-primary mt-1 font-mono text-lg font-bold">
                    {status.current_next_stop || "Đã hoàn thành"}
                  </p>
                </div>

                {/* Vertical delivery timeline */}
                <div className="space-y-2.5">
                  <p className="text-muted-foreground text-xs font-medium uppercase tracking-wide">Chuỗi điểm giao</p>
                  <ol className="relative space-y-2.5 pl-4 before:bg-border before:absolute before:top-2 before:bottom-2 before:left-[9px] before:w-px">
                    {completed.map((s) => (
                      <li key={`done-${s}`} className="relative flex items-center gap-2.5">
                        <span className="bg-success relative z-10 flex size-5 shrink-0 items-center justify-center rounded-full text-white">
                          <CheckCircle2 className="size-3" />
                        </span>
                        <span className="text-muted-foreground font-mono text-xs line-through">{s}</span>
                        <Badge variant="success" className="ml-auto text-[10px]">
                          Đã giao
                        </Badge>
                      </li>
                    ))}
                    {remaining.map((s) => {
                      const isNext = s === status.current_next_stop;
                      return (
                        <li key={`rem-${s}`} className="relative flex items-center gap-2.5">
                          <span
                            className={cn(
                              "relative z-10 flex size-5 shrink-0 items-center justify-center rounded-full border",
                              isNext
                                ? "border-primary bg-primary text-primary-foreground"
                                : "border-border bg-background text-muted-foreground",
                            )}
                          >
                            <span className="size-1.5 rounded-full bg-current" />
                          </span>
                          <span
                            className={cn("font-mono text-xs", isNext ? "font-bold text-primary" : "text-foreground")}
                          >
                            {s}
                          </span>
                          {isNext && <Badge className="ml-auto text-[10px]">Đang tới</Badge>}
                        </li>
                      );
                    })}
                    {totalStops === 0 && (
                      <li className="text-muted-foreground text-xs">Chưa có danh sách điểm giao.</li>
                    )}
                  </ol>
                </div>
              </CardContent>
            </Card>
          </div>
        </>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="shadow-xs">
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-2">
              <Play className="text-primary size-4" /> Phát lại chuyến
              <Badge variant="warning">Mô phỏng</Badge>
            </CardTitle>
            <CardDescription>
              Xe giả chạy dọc đường dự kiến từ kho qua các điểm giao, gửi GPS lên backend để quan sát ETA và rủi ro trễ
              thay đổi theo thời gian thực.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div className="grid gap-1.5">
                <Label className="text-xs font-medium">Tốc độ phát lại</Label>
                <div className="flex gap-1.5">
                  {Object.keys(REPLAY_INTERVAL_MS).map((name) => (
                    <Button
                      key={name}
                      type="button"
                      size="sm"
                      variant={replaySpeed === name ? "default" : "outline"}
                      disabled={!!replay}
                      onClick={() => setReplaySpeed(name)}
                    >
                      {name}
                    </Button>
                  ))}
                </div>
              </div>
              {replay ? (
                <Button variant="destructive" onClick={() => (stopReplay.current = true)}>
                  <Square />
                  Dừng ({replay.done}/{replay.total})
                </Button>
              ) : (
                <Button onClick={startReplay} disabled={busy || !status}>
                  <Play />
                  Phát lại chuyến {tripId}
                </Button>
              )}
            </div>

            {replay && (
              <div className="space-y-1.5">
                <div className="text-muted-foreground flex justify-between font-mono text-xs">
                  <span>Đang mô phỏng GPS…</span>
                  <span>
                    {replay.done}/{replay.total} điểm
                  </span>
                </div>
                <div className="bg-muted h-2 overflow-hidden rounded-full">
                  <div
                    className="bg-primary h-full rounded-full transition-all"
                    style={{ width: `${Math.round((replay.done / Math.max(replay.total, 1)) * 100)}%` }}
                  />
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="shadow-xs">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <MapPin className="text-primary size-4" /> Gửi tín hiệu GPS thủ công
            </CardTitle>
            <CardDescription>Mô phỏng thiết bị gửi tọa độ trực tiếp lên API GPS ingest.</CardDescription>
          </CardHeader>
          <CardContent>
            <form id="gps-form" className="grid gap-4 sm:grid-cols-3" onSubmit={sendGps}>
              <Field
                id="gps-lat"
                label="Latitude"
                type="number"
                step="any"
                value={lat}
                onChange={(e) => setLat(e.target.value)}
                required
              />
              <Field
                id="gps-lng"
                label="Longitude"
                type="number"
                step="any"
                value={lng}
                onChange={(e) => setLng(e.target.value)}
                required
              />
              <Field
                id="gps-speed"
                label="Tốc độ (km/h)"
                type="number"
                min="0"
                step="any"
                value={speed}
                onChange={(e) => setSpeed(e.target.value)}
                required
              />
            </form>
          </CardContent>
          <CardFooter className="flex-col items-stretch gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <Button type="submit" form="gps-form" disabled={busy || !!replay}>
                {busy ? <Loader2 className="animate-spin" /> : <Send />}
                {busy ? "Đang gửi GPS…" : "Gửi GPS & tính ETA"}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={busy || !!replay}
                onClick={simulateTrafficJam}
                className="border-warning/40 text-warning hover:bg-warning/10"
              >
                <AlertTriangle className="size-4" />
                Giả lập kẹt xe (8 km/h)
              </Button>
            </div>
            <SuccessAlert>{lastAction}</SuccessAlert>
            {pingLog.length > 0 && (
              <div className="bg-muted/40 space-y-1.5 rounded-xl border p-3">
                <p className="text-muted-foreground font-mono text-[11px] font-semibold uppercase">
                  Nhật ký GPS vừa gửi ({pingLog.length})
                </p>
                <div className="space-y-1">
                  {pingLog.map((item) => (
                    <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="font-mono text-muted-foreground">
                        {item.time} · ({item.lat}, {item.lng})
                      </span>
                      <span className="font-mono font-semibold">
                        {item.speed} km/h → ETA {item.eta ?? "—"}p
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardFooter>
        </Card>
      </div>
    </div>
  );
}
