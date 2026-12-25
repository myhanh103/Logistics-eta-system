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
  deliverTripStop,
  getTripStatus,
  listSimulationRoutes,
  ingestGps,
  listTrips,
  resetTrip,
  simulateTripRun,
  openTripStatusSocket,
} from "./trackingApi";
import LiveVehicleMap from "./LiveVehicleMap";
import LocationField from "@/features/places/LocationField";
import { getFleetMonitor } from "@/features/fleet/fleetApi";
import { ErrorAlert, Field, MapInfoBar, PageHeader, StatCard, SuccessAlert } from "@/shared/common";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/shared/ui/card";
import { Label } from "@/shared/ui/label";
import { Input } from "@/shared/ui/input";
import { cn } from "@/shared/utils";

const WS_RETRY_DELAY_MS = 3000;

const TRIP_STATUS = {
  PLANNED: "Chưa xuất phát",
  IN_TRANSIT: "Đang giao",
  COMPLETED: "Đã hoàn thành",
  DELIVERED: "Đã giao",
  CANCELLED: "Đã hủy",
};

const ROUTE_STATUS = { PLANNED: "chờ chạy", IN_PROGRESS: "đang chạy", COMPLETED: "đã xong" };
const ALL_STOPS_DONE = "COMPLETED_ALL";
const CLOSED_STOP = { FAILED: "Giao thất bại", CANCELLED: "Đã hủy" };

const ETA_SOURCE = {
  ML_ROUTE_ETA: { label: "Dự báo ML", variant: "success" },
  OSRM_NO_ML: { label: "Ước tính OSRM", variant: "warning" },
  FALLBACK_HAVERSINE: { label: "Ước lượng đường chim bay", variant: "warning" },
};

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

const REPLAY_INTERVAL_MS = { Chậm: 900, Vừa: 400, Nhanh: 120 };
function fmtVN(iso) {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "Chưa có";
  return d.toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false });
}

const fmtTime = (iso) =>
  new Date(iso).toLocaleTimeString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
  });

export function overlaySimulation(status, sim) {
  if (!status || !sim) return status;
  const frame = sim.run.frames[sim.index];
  const codes = sim.run.stops.map((s) => s.order_id);
  const path = sim.run.frames.map((f) => [f.lng, f.lat]);
  const line = path.slice(sim.index);
  return {
    ...status,
    status: frame.next_stop ? "IN_TRANSIT" : "COMPLETED",
    last_known_location: { lat: frame.lat, lng: frame.lng },
    last_timestamp: frame.at,
    completed_stops: frame.completed_stops,
    arrived_stops: frame.arrived ? [frame.next_stop] : [],
    remaining_stops: codes.filter((c) => !frame.completed_stops.includes(c)),
    current_next_stop: frame.next_stop,
    remaining_distance_km: frame.next_km,
    remaining_total_distance_km: frame.remaining_km,
    updated_eta_min: frame.eta_next_min,
    eta_to_last_stop_min: frame.eta_last_min,
    delay_risk: frame.delay_risk,
    eta_source: sim.run.source,
    eta_explanation: sim.run.eta_explanation,
    planned_geometry: status.planned_geometry || { type: "LineString", coordinates: path },
    remaining_geometry: line.length > 1 ? { type: "LineString", coordinates: line } : null,
    stops: (status.stops || []).map((s) =>
      codes.includes(s.order_id)
        ? { ...s, status: frame.completed_stops.includes(s.order_id) ? "COMPLETED" : "PENDING" }
        : s,
    ),
  };
}

export default function LiveTrackingPage({ openTripId, openTripTurn, onReroute }) {
  const [tripId, setTripId] = useState(openTripId || "TRIP_101");
  const [sourceTripId, setSourceTripId] = useState("");
  const shownTripId = sourceTripId || tripId;
  const [sim, setSim] = useState(null);
  const [replaySpeed, setReplaySpeed] = useState("Vừa");
  const simRequest = useRef(0);
  const [pickedPlace, setPickedPlace] = useState(undefined);
  const [speed, setSpeed] = useState("28");
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(false);
  const [lastAction, setLastAction] = useState("");
  const [pingLog, setPingLog] = useState([]);
  const [wsConnected, setWsConnected] = useState(false);
  const queryClient = useQueryClient();
  const user = useSelector((state) => state.auth.user);
  const canManageTrip = user?.role === "manager" || user?.role === "admin";

  const {
    data: liveStatus,
    error: statusQueryError,
    refetch: refresh,
  } = useQuery({
    queryKey: ["trip-status", shownTripId],
    queryFn: () => getTripStatus(shownTripId),
    refetchInterval: wsConnected ? false : 10000,
  });
  const { data: fleet = [] } = useQuery({
    queryKey: ["fleet-monitor"],
    queryFn: getFleetMonitor,
    enabled: canManageTrip,
  });
  const vehicleType = fleet.find((r) => r.trip_id === shownTripId)?.vehicle_type;
  const status = overlaySimulation(liveStatus, sim);
  const simPlaying = !!sim?.playing;
  const error = actionError || statusQueryError?.message || "";

  const { data: savedTrips = [], refetch: refetchTrips } = useQuery({
    queryKey: ["trips"],
    queryFn: listTrips,
  });
  const isSimulationTrip = savedTrips.some((t) => t.trip_id === tripId && t.is_simulation);
  const isManagedRoute = tripId.startsWith("RT-");
  const isCancelled = status?.status === "CANCELLED";
  const { data: routeChoices = [], error: routeChoicesError } = useQuery({
    queryKey: ["simulation-routes"],
    queryFn: listSimulationRoutes,
    enabled: canManageTrip && isSimulationTrip,
  });

  useEffect(() => {
    if (openTripId) selectTrip(openTripId);
  }, [openTripId, openTripTurn]);

  useEffect(() => {
    if (!shownTripId) return undefined;
    let active = true;
    let socket;
    let retryTimer;

    function connect() {
      socket = openTripStatusSocket(shownTripId);
      socket.onopen = () => {
        if (active) setWsConnected(true);
      };
      socket.onmessage = (event) => {
        if (!active) return;
        try {
          const data = JSON.parse(event.data);
          if (data.error) return;
          queryClient.setQueryData(["trip-status", shownTripId], data);
        } catch (error) {
          console.warn("Bỏ qua gói dữ liệu chuyến không hợp lệ", error);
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
  }, [shownTripId, queryClient]);

  const lastSeen = liveStatus?.last_known_location;
  const gpsPlace = pickedPlace === undefined ? lastSeen && { ...lastSeen, name: "Vị trí xe gần nhất" } : pickedPlace;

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

  async function deliverStopNow(orderId) {
    setBusy(true);
    setActionError("");
    try {
      await deliverTripStop(tripId, orderId);
      setLastAction(`Đã xác nhận giao điểm ${orderId}.`);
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
    if (!simPlaying) return undefined;
    const timer = setTimeout(() => {
      setSim((cur) => {
        if (!cur?.playing) return cur;
        const last = cur.run.frames.length - 1;
        const index = Math.min(cur.index + 1, last);
        return { ...cur, index, playing: index < last };
      });
    }, REPLAY_INTERVAL_MS[replaySpeed]);
    return () => clearTimeout(timer);
  }, [simPlaying, sim?.index, sim?.run, replaySpeed]);

  function closeSimulation() {
    simRequest.current += 1;
    setSim(null);
  }

  function selectTrip(id) {
    closeSimulation();
    setSourceTripId("");
    setPickedPlace(undefined);
    setActionError("");
    setTripId(id);
  }

  function chooseSource(id) {
    closeSimulation();
    setSourceTripId(id);
    if (id) runSimulation(false, id, false);
  }

  async function runSimulation(withJam, source = shownTripId, playing = true) {
    const request = (simRequest.current += 1);
    const current = withJam && sim?.playing ? sim : null;
    setBusy(true);
    setActionError("");
    setLastAction("");
    try {
      const run = await simulateTripRun(source, {
        jamAt: withJam ? (current?.run.frames[current.index].progress ?? 0) : undefined,
        startAt: current?.run.start_at || routeChoices.find((r) => r.trip_id === source)?.started_at || undefined,
      });
      if (request !== simRequest.current) return;
      setSim({ run, index: current ? current.index : 0, playing });
    } catch (e) {
      if (request === simRequest.current) setActionError(e.message);
    } finally {
      setBusy(false);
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
        lat: gpsPlace.lat,
        lng: gpsPlace.lng,
        speed_kmh: Number(speed),
        timestamp: new Date(Math.max(Date.now(), (Date.parse(status?.last_timestamp || "") || 0) + 1000)).toISOString(),
      });
      setLastAction(data.message);
      setPingLog((prev) => [
        {
          id: Date.now(),
          time: new Date().toLocaleTimeString("vi-VN"),
          place: gpsPlace.name,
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

  const risk = (status?.delay_risk || "").toLowerCase();
  const completed = status?.completed_stops || [];
  const remaining = status?.remaining_stops || [];
  const closed = (status?.stops || []).filter((s) => CLOSED_STOP[s.status]);
  const failed = closed.filter((s) => s.status === "FAILED");
  const nextStop = isCancelled || status?.current_next_stop === ALL_STOPS_DONE ? null : status?.current_next_stop;
  const hasEta = !!nextStop;
  const arrived = new Set(status?.arrived_stops || []);
  const totalStops = completed.length + remaining.length + failed.length;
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
            {!isManagedRoute && !sourceTripId && (
              <Button variant="outline" onClick={resetTripNow} disabled={busy || !status || !!sim}>
                <RotateCcw />
                Đặt lại chuyến
              </Button>
            )}
            {canManageTrip && !isManagedRoute && !isSimulationTrip && (
              <Button
                variant="outline"
                onClick={deleteTripNow}
                disabled={busy || !status || !!sim}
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
                disabled={simPlaying}
                onChange={(e) => selectTrip(e.target.value)}
                onFocus={() => refetchTrips()}
                placeholder="TRIP_101"
              />
              <datalist id="saved-trips">
                {savedTrips.map((t) => (
                  <option key={t.trip_id} value={t.trip_id}>
                    {`${t.is_simulation ? "Mô phỏng · " : ""}${TRIP_STATUS[t.status] || t.status} · ${t.stops_completed}/${t.stops_total} điểm`}
                  </option>
                ))}
              </datalist>
            </div>
            {isSimulationTrip && canManageTrip && (
              <div className="grid min-w-0 gap-1.5">
                <Label htmlFor="simulation-route" className="text-xs font-medium">
                  Tuyến muốn mô phỏng
                </Label>
                <select
                  id="simulation-route"
                  className="border-input bg-background h-9 w-full max-w-full rounded-md border px-3 text-sm shadow-xs sm:w-80"
                  value={sourceTripId}
                  disabled={simPlaying}
                  onChange={(e) => chooseSource(e.target.value)}
                >
                  <option value="">Chuyến mẫu {tripId}</option>
                  {routeChoices.map((r) => (
                    <option key={r.trip_id} value={r.trip_id}>
                      {`Tuyến #${r.route_id} · ${r.shipper_name} · ${ROUTE_STATUS[r.status] || r.status} · ${r.stops} điểm`}
                    </option>
                  ))}
                </select>
              </div>
            )}
            {isSimulationTrip && (
              <Badge variant="warning" className="h-9 px-3">
                Mô phỏng
              </Badge>
            )}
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
                disabled={simPlaying}
                onClick={() => selectTrip(t.trip_id)}
                className="h-7 px-2.5 font-mono text-xs"
              >
                {t.trip_id}
                {t.is_simulation && " · Mô phỏng"}
              </Button>
            ))}
          </CardContent>
        )}
      </Card>

      <ErrorAlert title={actionError ? "Thao tác chưa thực hiện được" : "Không lấy được trạng thái chuyến"}>
        {error}
      </ErrorAlert>
      <ErrorAlert title="Không tải được danh sách tuyến để mô phỏng">{routeChoicesError?.message}</ErrorAlert>
      {isSimulationTrip && canManageTrip && !routeChoicesError && (
        <p className="text-muted-foreground text-sm">
          {routeChoices.length
            ? "Chọn một tuyến trong hệ thống để chạy thử trên đường và điểm giao của tuyến đó. Đơn hàng, vị trí xe và thông báo thật không bị thay đổi."
            : "Hệ thống chưa có tuyến nào để chọn. Bạn vẫn chạy được chuyến mẫu."}
        </p>
      )}

      {sim && (
        <div className="border-warning/40 bg-warning/10 rounded-xl border p-3 text-sm" role="status">
          <strong>Đang xem mô phỏng</strong> · {fmtTime(sim.run.frames[sim.index].at)}
          {sim.run.frames[sim.index].jammed && " · xe đang kẹt"} — số liệu bên dưới là của xe giả, không phải GPS thật.
        </div>
      )}

      {hasEta && (risk === "at_risk" || risk === "late") && status.last_known_location && (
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
                Bạn có thể tìm tuyến đường thay thế từ vị trí hiện tại của xe tới điểm giao tiếp theo ({nextStop}).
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
              icon={CircleDot}
              valueClassName="text-lg"
            />
            <StatCard
              label="ETA tới điểm tiếp theo"
              value={hasEta ? `${status.updated_eta_min} phút` : "—"}
              hint={
                hasEta && status.eta_to_last_stop_min != null
                  ? `Tới điểm cuối: ${status.eta_to_last_stop_min} phút`
                  : undefined
              }
              icon={Clock3}
            />
            <StatCard
              label="Quãng đường tiếp theo"
              value={hasEta ? `${status.remaining_distance_km} km` : "—"}
              hint={
                hasEta && status.remaining_total_distance_km != null
                  ? `Còn lại tổng cộng: ${status.remaining_total_distance_km} km`
                  : undefined
              }
              icon={RouteIcon}
            />
            <StatCard
              label="Rủi ro trễ"
              value={hasEta ? RISK[risk]?.label || status.delay_risk : "—"}
              icon={AlertTriangle}
              tone={(hasEta && RISK[risk]?.tone) || "default"}
              valueClassName={cn("text-lg", hasEta && RISK[risk]?.className)}
              className={hasEta ? RISK[risk]?.card : undefined}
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
                  {hasEta && ETA_SOURCE[status.eta_source] && (
                    <Badge variant={ETA_SOURCE[status.eta_source].variant}>
                      <BrainCircuit />
                      ETA: {ETA_SOURCE[status.eta_source].label}
                    </Badge>
                  )}
                  {hasEta && status.eta_explanation && (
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
                    vehicleType={vehicleType}
                    remainingGeometry={status.remaining_geometry}
                    plannedGeometry={status.planned_geometry}
                  />
                  <MapInfoBar
                    items={[
                      { label: "Xe", value: status.vehicle_id || "—", icon: Navigation },
                      { label: "ETA tiếp theo", value: hasEta ? `${status.updated_eta_min} phút` : "—", icon: Clock3 },
                      {
                        label: "Rủi ro trễ",
                        value: hasEta ? RISK[risk]?.label || status.delay_risk : "—",
                        icon: AlertTriangle,
                      },
                    ]}
                  />
                </div>
                <div className="text-muted-foreground mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-xs">
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-foreground" /> Xe
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-primary" /> Đang thực hiện
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-warning" /> Nguy cơ trễ
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-destructive" /> Trễ hạn
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-neutral" /> Chưa giao
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-success" /> Đã giao
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="h-1 w-4 rounded-full bg-primary" /> Đường còn lại
                  </span>
                  {status.planned_geometry && (
                    <span className="flex items-center gap-1.5">
                      <span className="h-0 w-4 border-t-2 border-dashed border-chart-2" /> Đường dự kiến
                    </span>
                  )}
                </div>
                {!sim && hasEta && !isManagedRoute && !status.remaining_geometry && (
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
                  {failed.length > 0 && ` · ${failed.length} điểm thất bại`}
                  {arrived.size > 0 && ` · đã tới ${arrived.size} điểm, chờ xác nhận giao`}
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
                    {nextStop || (isCancelled ? "Chuyến đã hủy" : "Đã hoàn thành")}
                  </p>
                </div>

                <div className="space-y-2.5">
                  <p className="text-muted-foreground text-xs font-medium uppercase tracking-wide">Chuỗi điểm giao</p>
                  <ol className="relative space-y-2.5 pl-4 before:bg-border before:absolute before:top-2 before:bottom-2 before:left-[9px] before:w-px">
                    {completed.map((s) => (
                      <li key={`done-${s}`} className="relative flex items-center gap-2.5">
                        <span className="bg-success relative z-10 flex size-5 shrink-0 items-center justify-center rounded-full text-background">
                          <CheckCircle2 className="size-3" />
                        </span>
                        <span className="text-muted-foreground font-mono text-xs line-through">{s}</span>
                        <Badge variant="success" className="ml-auto text-[10px]">
                          Đã giao
                        </Badge>
                      </li>
                    ))}
                    {remaining.map((s) => {
                      const isNext = s === nextStop;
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
                          {arrived.has(s) ? (
                            <span className="ml-auto flex items-center gap-1.5">
                              <Badge variant="secondary" className="text-[10px]">
                                Đã tới · chờ xác nhận
                              </Badge>
                              {!isManagedRoute && !sourceTripId && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  className="h-6 px-2 text-[11px]"
                                  disabled={busy || !!sim}
                                  onClick={() => deliverStopNow(s)}
                                >
                                  Đã giao
                                </Button>
                              )}
                            </span>
                          ) : (
                            isNext && <Badge className="ml-auto text-[10px]">Đang tới</Badge>
                          )}
                        </li>
                      );
                    })}
                    {closed.map((s) => (
                      <li key={`closed-${s.order_id}`} className="relative flex items-center gap-2.5">
                        <span className="bg-muted text-muted-foreground relative z-10 size-5 shrink-0 rounded-full border" />
                        <span className="text-muted-foreground font-mono text-xs">{s.order_id}</span>
                        <Badge
                          variant={s.status === "FAILED" ? "destructive" : "secondary"}
                          className="ml-auto text-[10px]"
                        >
                          {CLOSED_STOP[s.status]}
                        </Badge>
                      </li>
                    ))}
                    {totalStops + closed.length === 0 && (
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
              Xe giả chạy hết chuyến từ kho theo nhịp dự báo. Kẹt xe là 1 km chạy 8 km/h. Chuyến thật không bị thay đổi.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-1.5">
              <Label className="text-xs font-medium">Tốc độ phát lại</Label>
              <div className="flex gap-1.5">
                {Object.keys(REPLAY_INTERVAL_MS).map((name) => (
                  <Button
                    key={name}
                    type="button"
                    size="sm"
                    variant={replaySpeed === name ? "default" : "outline"}
                    onClick={() => setReplaySpeed(name)}
                  >
                    {name}
                  </Button>
                ))}
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              {simPlaying ? (
                <Button variant="destructive" onClick={() => setSim((cur) => ({ ...cur, playing: false }))}>
                  <Square />
                  Dừng
                </Button>
              ) : (
                <Button onClick={() => runSimulation(false)} disabled={busy || !liveStatus}>
                  <Play />
                  {sourceTripId ? "Chạy mô phỏng" : `Phát lại chuyến ${tripId}`}
                </Button>
              )}
              <Button
                type="button"
                variant="outline"
                onClick={() => runSimulation(true)}
                disabled={busy || !liveStatus || (simPlaying && !!sim.run.jam)}
                className="border-warning/40 text-warning hover:bg-warning/10"
              >
                <AlertTriangle className="size-4" />
                Giả lập kẹt xe (8 km/h)
              </Button>
              {sim && !simPlaying && (
                <Button variant="outline" onClick={() => (sourceTripId ? chooseSource("") : closeSimulation())}>
                  {sourceTripId ? "Bỏ chọn tuyến" : "Về trạng thái thật"}
                </Button>
              )}
            </div>
            {sim && <SimulationResult sim={sim} />}
          </CardContent>
        </Card>

        {!isManagedRoute && !sourceTripId && (
          <Card className="shadow-xs">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <MapPin className="text-primary size-4" /> Gửi tín hiệu GPS thủ công
              </CardTitle>
              <CardDescription>Dùng để thử: đặt xe ở một nơi rồi tính lại giờ tới.</CardDescription>
            </CardHeader>
            <CardContent>
              <form id="gps-form" className="grid gap-4 sm:grid-cols-3" onSubmit={sendGps}>
                <div className="sm:col-span-2">
                  <LocationField id="gps-place" label="Vị trí xe" value={gpsPlace} onChange={setPickedPlace} />
                </div>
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
                <Button type="submit" form="gps-form" disabled={busy || !!sim || !gpsPlace}>
                  {busy ? <Loader2 className="animate-spin" /> : <Send />}
                  {busy ? "Đang gửi GPS…" : "Gửi GPS & tính ETA"}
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
                          {item.time} · {item.place}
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
        )}
      </div>
    </div>
  );
}

function SimulationResult({ sim }) {
  const { run, index } = sim;
  const frame = run.frames[index];
  return (
    <div className="space-y-3">
      <div className="space-y-1.5">
        <div className="text-muted-foreground flex justify-between text-xs">
          <span>
            {fmtTime(frame.at)} · còn {frame.remaining_km} km
            {frame.jammed && " · đang kẹt xe"}
          </span>
          <span>{Math.round(frame.progress * 100)}%</span>
        </div>
        <div className="bg-muted h-2 overflow-hidden rounded-full">
          <div
            className={cn("h-full rounded-full transition-all", frame.jammed ? "bg-warning" : "bg-primary")}
            style={{ width: `${frame.progress * 100}%` }}
          />
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead className="text-muted-foreground text-left">
            <tr>
              <th className="py-1 pr-2 font-medium">Điểm</th>
              <th className="py-1 pr-2 font-medium">Dự báo tới</th>
              <th className="py-1 pr-2 font-medium">{run.jam ? "Khi kẹt xe" : "Mô phỏng"}</th>
              <th className="py-1 font-medium">Hạn giao</th>
            </tr>
          </thead>
          <tbody>
            {run.stops.map((s) => (
              <tr key={s.order_id} className="border-t">
                <td className="py-1 pr-2 font-mono">{s.order_id}</td>
                <td className="py-1 pr-2">{fmtTime(s.planned_at)}</td>
                <td className="py-1 pr-2">
                  {fmtTime(s.simulated_at)}
                  {s.delay_min >= 0.5 && <span className="text-warning"> (+{Math.round(s.delay_min)} phút)</span>}
                </td>
                <td className={cn("py-1", s.late && "text-destructive font-semibold")}>
                  {s.deadline ? `${fmtVN(s.deadline)}${s.late ? " · trễ" : ""}` : "Không có"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
