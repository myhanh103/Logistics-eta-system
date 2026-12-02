import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  BrainCircuit,
  CircleDot,
  Clock3,
  Loader2,
  MapPin,
  Navigation,
  Play,
  RefreshCw,
  Route as RouteIcon,
  Send,
  Square,
} from "lucide-react";

import { getTripReplay, getTripStatus, ingestGps, listTrips, resetTrip } from "../services/trackingApi";
import LiveVehicleMap from "../components/LiveVehicleMap";
import { ErrorAlert, Field, PageHeader, StatCard, SuccessAlert } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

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
  on_time: { label: "Đúng giờ", className: "text-success" },
  at_risk: { label: "Có nguy cơ trễ", className: "text-warning" },
  late: { label: "Trễ", className: "text-destructive" },
};

// Phát lại: mỗi điểm GPS mô phỏng gửi cách nhau bao lâu (thời gian thật)
const REPLAY_INTERVAL_MS = { "Chậm": 1500, "Vừa": 800, "Nhanh": 300 };
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export default function LiveTrackingPage({ openTripId }) {
  const [tripId, setTripId] = useState(openTripId || "TRIP_101");
  const [savedTrips, setSavedTrips] = useState([]);
  const [replay, setReplay] = useState(null); // { done, total } khi đang phát lại
  const [replaySpeed, setReplaySpeed] = useState("Vừa");
  const stopReplay = useRef(false);
  const [status, setStatus] = useState(null);
  const [lat, setLat] = useState("10.7760");
  const [lng, setLng] = useState("106.7062");
  const [speed, setSpeed] = useState("28");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [lastAction, setLastAction] = useState("");

  async function refresh() {
    try {
      const data = await getTripStatus(tripId);
      setStatus(data);
      setError("");
      if (data.last_known_location) {
        setLat(String(data.last_known_location.lat));
        setLng(String(data.last_known_location.lng));
      }
    } catch (e) {
      setError(e.message);
    }
  }

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 10000);
    return () => clearInterval(id);
  }, [tripId]);

  useEffect(() => {
    listTrips().then(setSavedTrips).catch(() => {});
    return () => {
      stopReplay.current = true; // rời trang thì dừng phát lại
    };
  }, []);

  // Phát lại chuyến: đặt lại chuyến, lấy điểm dọc đường dự kiến và gửi lần lượt vào /gps/ingest.
  // Thời gian GPS là giờ mô phỏng: bắt đầu từ bây giờ, tăng theo quãng đường / tốc độ ở ô "Tốc độ".
  async function startReplay() {
    setError("");
    setLastAction("");
    stopReplay.current = false;
    try {
      await resetTrip(tripId);
      const { points } = await getTripReplay(tripId);
      if (!points.length) throw new Error("Chuyến chưa có đường dự kiến để phát lại.");
      const speedKmh = Math.max(Number(speed) || 25, 5);
      let simTime = Date.now();
      setReplay({ done: 0, total: points.length });
      for (let i = 0; i < points.length && !stopReplay.current; i += 1) {
        const p = points[i];
        simTime += Math.max((p.distance_m / (speedKmh / 3.6)) * 1000, 1000);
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
      setError(e.message);
    } finally {
      setReplay(null);
    }
  }

  async function sendGps(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await ingestGps({
        trip_id: tripId,
        device_id: status?.vehicle_id || "TRUCK_01",
        lat: Number(lat),
        lng: Number(lng),
        speed_kmh: Number(speed),
        // Sau khi phát lại, giờ GPS cuối là giờ mô phỏng (có thể muộn hơn bây giờ)
        timestamp: new Date(
          Math.max(Date.now(), (Date.parse(status?.last_timestamp || "") || 0) + 1000)
        ).toISOString(),
      });
      setLastAction(data.message);
      await refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const risk = (status?.delay_risk || "").toLowerCase();
  const completed = status?.completed_stops || [];
  const remaining = status?.remaining_stops || [];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Tuần 4 · Thời gian thực"
        title="Theo dõi chuyến giao"
        description="Theo dõi trạng thái chuyến, gửi GPS và cập nhật ETA."
        actions={
          <Button variant="outline" onClick={refresh}>
            <RefreshCw />
            Làm mới trạng thái
          </Button>
        }
      />

      <Card className="py-4">
        <CardContent className="flex flex-col gap-3 px-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="grid gap-2">
            <Label htmlFor="trip-id">Mã chuyến đi</Label>
            <Input
              id="trip-id"
              className="sm:w-56"
              value={tripId}
              list="saved-trips"
              disabled={!!replay}
              onChange={(e) => setTripId(e.target.value)}
              onFocus={() => listTrips().then(setSavedTrips).catch(() => {})}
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
          <span className="text-muted-foreground flex items-center gap-2 text-sm">
            <span className="relative flex size-2">
              <span className="bg-success absolute inline-flex size-full animate-ping rounded-full opacity-75" />
              <span className="bg-success relative inline-flex size-2 rounded-full" />
            </span>
            Tự cập nhật trạng thái mỗi 10 giây
          </span>
        </CardContent>
      </Card>

      <ErrorAlert title="Không lấy được trạng thái chuyến">{error}</ErrorAlert>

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
                status.eta_to_last_stop_min != null
                  ? `Tới điểm cuối: ${status.eta_to_last_stop_min} phút`
                  : undefined
              }
              icon={Clock3}
            />
            <StatCard
              label="Quãng đường tới điểm tiếp theo"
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
              valueClassName={cn("text-lg", RISK[risk]?.className)}
            />
          </div>

          <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
            <Card>
              <CardHeader>
                <CardTitle>Vị trí phương tiện</CardTitle>
                <CardDescription className="flex flex-wrap items-center gap-2">
                  <span>
                    Xe {status.vehicle_id} · Cập nhật: {status.last_timestamp || "Chưa có"}
                  </span>
                  {ETA_SOURCE[status.eta_source] && (
                    <Badge variant={ETA_SOURCE[status.eta_source].variant}>
                      <BrainCircuit />
                      ETA: {ETA_SOURCE[status.eta_source].label}
                    </Badge>
                  )}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <LiveVehicleMap
                  location={status.last_known_location}
                  stops={status.stops || []}
                  nextStopId={status.current_next_stop}
                  remainingGeometry={status.remaining_geometry}
                  plannedGeometry={status.planned_geometry}
                />
                <div className="text-muted-foreground mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs">
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-[#0f172a]" /> Xe
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-[#ea580c]" /> Điểm tiếp theo
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-[#71717a]" /> Chưa giao
                  </span>
                  <span className="flex items-center gap-1.5">
                    <span className="size-2.5 rounded-full bg-[#15803d]" /> Đã giao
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
                    Gửi một tín hiệu GPS để tính đường còn lại và ETA mới.
                  </p>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Tiến độ giao hàng</CardTitle>
                <CardDescription>
                  Đã giao {completed.length}/{completed.length + remaining.length} điểm
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-5 text-sm">
                <div className="bg-primary/5 border-primary/20 rounded-lg border p-3">
                  <p className="text-muted-foreground flex items-center gap-1 text-xs">
                    <Navigation className="size-3.5" /> Điểm tiếp theo
                  </p>
                  <p className="text-primary mt-1 text-lg font-semibold">{status.current_next_stop || "—"}</p>
                </div>
                <div className="grid gap-2">
                  <p className="text-muted-foreground text-xs">Đã hoàn thành</p>
                  <div className="flex flex-wrap gap-1.5">
                    {completed.length ? (
                      completed.map((s) => (
                        <Badge key={s} variant="success">
                          {s}
                        </Badge>
                      ))
                    ) : (
                      <span className="text-muted-foreground">Chưa có</span>
                    )}
                  </div>
                </div>
                <div className="grid gap-2">
                  <p className="text-muted-foreground text-xs">Còn lại</p>
                  <div className="flex flex-wrap gap-1.5">
                    {remaining.length ? (
                      remaining.map((s) => (
                        <Badge key={s} variant="outline">
                          {s}
                        </Badge>
                      ))
                    ) : (
                      <span className="text-muted-foreground">Không còn điểm giao</span>
                    )}
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        </>
      )}

      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2">
            <Play className="size-4" /> Phát lại chuyến
            <Badge variant="warning">Mô phỏng</Badge>
          </CardTitle>
          <CardDescription>
            Xe giả chạy dọc đường dự kiến từ kho qua các điểm giao, gửi GPS lên backend để xem ETA và rủi ro trễ
            thay đổi. Chuyến được đặt lại về lúc xuất phát trước khi phát. Đây không phải dữ liệu GPS thật.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4 sm:flex-row sm:items-end">
          <div className="grid gap-2">
            <Label>Tốc độ phát lại</Label>
            <div className="flex gap-1">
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
          <p className="text-muted-foreground text-xs sm:flex-1">
            Xe chạy theo tốc độ ở ô “Tốc độ (km/h)” bên dưới; giờ GPS là giờ mô phỏng bắt đầu từ bây giờ.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <MapPin className="size-4" /> Gửi tín hiệu GPS
          </CardTitle>
          <CardDescription>Mô phỏng thiết bị gửi vị trí lên API GPS ingest.</CardDescription>
        </CardHeader>
        <CardContent>
          <form id="gps-form" className="grid gap-4 sm:grid-cols-3" onSubmit={sendGps}>
            <Field id="gps-lat" label="Latitude" type="number" step="any" value={lat} onChange={(e) => setLat(e.target.value)} required />
            <Field id="gps-lng" label="Longitude" type="number" step="any" value={lng} onChange={(e) => setLng(e.target.value)} required />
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
        <CardFooter className="flex-col items-stretch gap-4 sm:flex-row sm:items-center">
          <Button type="submit" form="gps-form" disabled={busy || !!replay}>
            {busy ? <Loader2 className="animate-spin" /> : <Send />}
            {busy ? "Đang gửi GPS…" : "Gửi GPS và tính lại ETA"}
          </Button>
          <div className="flex-1">
            <SuccessAlert>{lastAction}</SuccessAlert>
          </div>
        </CardFooter>
      </Card>
    </div>
  );
}
