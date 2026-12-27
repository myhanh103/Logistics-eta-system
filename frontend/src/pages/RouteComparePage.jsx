import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpDown,
  BrainCircuit,
  CalendarClock,
  CheckCircle2,
  Clock3,
  Flag,
  Gauge,
  Loader2,
  MapPin,
  Printer,
  RotateCcw,
  Route as RouteIcon,
  Truck,
} from "lucide-react";

import { compareRoutes } from "../services/routesApi";
import { createTrip } from "../services/trackingApi";
import { reversePlace } from "../services/geocodeApi";
import RouteMap from "../components/RouteMap";
import PlacePicker from "../components/PlacePicker";
import { ErrorAlert, Field, MapFrame, PageHeader } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { routeColor } from "@/lib/routeColors";

// Điểm mẫu điều phối tại TP.HCM để demo nhanh. Có thể tìm địa điểm bất kỳ hoặc bấm lên bản đồ.
const PRESETS = [
  { name: "Chợ Bến Thành, Quận 1", lat: 10.773233, lng: 106.697935 },
  { name: "Landmark 81, Bình Thạnh", lat: 10.79482, lng: 106.72195 },
  { name: "Cảng Cát Lái, TP. Thủ Đức", lat: 10.7589, lng: 106.7946 },
  { name: "Sân bay Tân Sơn Nhất", lat: 10.8185, lng: 106.6588 },
];

const STEPS = [
  { label: "Nhập chuyến đi", hint: "Điểm đi, đến & giờ chạy" },
  { label: "So sánh tuyến", hint: "OSRM & dự báo ML" },
  { label: "Đề xuất", hint: "Tuyến tối ưu ETA" },
];

const formatNumber = (value, digits = 1) => Number(value).toLocaleString("vi-VN", { maximumFractionDigits: digits });

function computeArrivalClock(departureStr, durationMin) {
  const start = Date.parse(departureStr);
  if (Number.isNaN(start) || durationMin == null) return null;
  const arrival = new Date(start + Number(durationMin) * 60_000);
  return arrival.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
}

function toLocalDatetimeInput(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function Steps({ screen }) {
  return (
    <ol className="bg-card grid gap-2 rounded-xl border p-3 shadow-xs sm:grid-cols-3 sm:gap-4">
      {STEPS.map((item, index) => {
        const step = index + 1;
        const done = screen > step;
        const active = screen === step;
        return (
          <li
            key={item.label}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 transition-colors",
              active && "bg-primary/10 border-primary/25 border",
              done && "bg-success/8 border-success/20 border",
              !active && !done && "opacity-65",
            )}
          >
            <span
              className={cn(
                "flex size-7 shrink-0 items-center justify-center rounded-full font-mono text-xs font-semibold",
                active && "bg-primary text-primary-foreground",
                done && "bg-success text-white",
                !active && !done && "bg-muted text-muted-foreground",
              )}
            >
              {done ? <CheckCircle2 className="size-4" /> : String(step).padStart(2, "0")}
            </span>
            <div className="min-w-0 leading-tight">
              <p className={cn("truncate text-sm font-semibold", active && "text-primary")}>{item.label}</p>
              <p className="text-muted-foreground truncate text-xs">{item.hint}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function MapPreview({
  routes = [],
  recommendedRouteId = null,
  onlyRecommended = false,
  selectedRouteId = null,
  onSelectRoute,
  origin,
  destination,
  onMapClick,
  pickHint,
  className,
}) {
  // Màn hình 3 chỉ hiển thị tuyến được đề xuất.
  const visibleRoutes = onlyRecommended ? routes.filter((route) => route.route_id === recommendedRouteId) : routes;

  return (
    <MapFrame className={cn("h-[440px] lg:h-full lg:min-h-[520px]", className)}>
      <RouteMap
        routes={visibleRoutes}
        recommendedRouteId={recommendedRouteId}
        selectedRouteId={selectedRouteId}
        onSelectRoute={onSelectRoute}
        origin={origin}
        destination={destination}
        onMapClick={onMapClick}
      />
      {pickHint && (
        <div className="pointer-events-none absolute inset-x-0 top-14 z-[400] flex justify-center">
          <Badge className="px-3 py-1 shadow-md">{pickHint}</Badge>
        </div>
      )}
      <div className="pointer-events-none absolute top-3 left-3 z-[400] flex flex-wrap gap-2">
        <Badge variant="outline" className="bg-background/90 shadow-sm backdrop-blur-md">
          <MapPin className="text-primary" />
          Khu vực TP.HCM
        </Badge>
      </div>
      <div className="pointer-events-none absolute bottom-3 left-3 z-[400]">
        <Badge variant="outline" className="bg-background/90 text-muted-foreground shadow-sm backdrop-blur-md">
          {visibleRoutes.length > 0 ? "Tuyến đường OSRM · chưa có GPS realtime" : "Bản đồ OpenGIS Việt Nam · sẵn sàng"}
        </Badge>
      </div>
      {visibleRoutes.length > 1 && (
        <div className="bg-background/90 absolute top-3 right-3 z-[400] flex flex-col gap-1.5 rounded-lg border px-3 py-2.5 text-xs shadow-sm backdrop-blur-md">
          {visibleRoutes.map((route) => {
            const color = routeColor(route.route_id, routes, recommendedRouteId);
            const isBest = route.route_id === recommendedRouteId;
            return (
              <span key={route.route_id} className="flex items-center gap-2 font-medium">
                <span
                  className="w-5 rounded-full"
                  style={isBest ? { height: 4, background: color } : { height: 0, borderTop: `2px dashed ${color}` }}
                />
                <span>
                  Tuyến {route.route_id}
                  {isBest ? " (Đề xuất)" : ""}
                </span>
              </span>
            );
          })}
        </div>
      )}
    </MapFrame>
  );
}

function SourceBadge({ usesML }) {
  return usesML ? (
    <Badge variant="success">
      <BrainCircuit />
      Dự báo ML
    </Badge>
  ) : (
    <Badge variant="warning">
      <Clock3 />
      Ước tính OSRM
    </Badge>
  );
}

const RECENT_KEY = "logistics_recent_routes";

function readRecentRoutes() {
  try {
    const raw = localStorage.getItem(RECENT_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

export default function RouteComparePage({ onOpenTrip, rerouteSeed }) {
  const [screen, setScreen] = useState(1);

  // Địa điểm: { name, lat, lng, display_name? }
  const [origin, setOrigin] = useState(PRESETS[0]);
  const [destination, setDestination] = useState(PRESETS[1]);

  // Điểm sẽ được đặt khi bấm lên bản đồ: "origin" | "destination" | null
  const [pickTarget, setPickTarget] = useState(null);
  // Điểm sẽ được điền khi bấm nút mẫu
  const [presetTarget, setPresetTarget] = useState("destination");
  const [departure, setDeparture] = useState("2026-10-30T08:00");
  const [recentRoutes, setRecentRoutes] = useState(() => readRecentRoutes());

  // Dữ liệu thực tế nhận từ FastAPI
  const [routes, setRoutes] = useState([]);
  const [recommendedRouteId, setRecommendedRouteId] = useState(null);
  const [selectedRouteId, setSelectedRouteId] = useState(null);

  useEffect(() => {
    if (!rerouteSeed) return;
    if (rerouteSeed.origin) setOrigin(rerouteSeed.origin);
    if (rerouteSeed.destination) setDestination(rerouteSeed.destination);
    setRoutes([]);
    setRecommendedRouteId(null);
    setScreen(1);
  }, [rerouteSeed?.ts]);
  // Server Cache (ghi): so sánh tuyến & tạo chuyến (1-click dispatch) đều là 1 lượt gọi do
  // người dùng bấm, dùng useMutation thay vì useState thủ công cho loading/error.
  const compareRoutesMutation = useMutation({ mutationFn: compareRoutes });
  const createTripMutation = useMutation({ mutationFn: createTrip });
  const loading = compareRoutesMutation.isPending;
  const creatingTrip = createTripMutation.isPending;
  const [tripError, setTripError] = useState("");
  const [message, setMessage] = useState("");

  // Backend trả prediction_source = "ml_random_forest" khi model ML dự báo được,
  // "osrm_fallback_not_ml" khi model chưa sẵn sàng.
  const usesML = routes.length > 0 && routes.every((route) => route.prediction_source === "ml_random_forest");

  const recommendedRoute = routes.find((route) => route.route_id === recommendedRouteId);

  function swapPlaces() {
    setOrigin(destination);
    setDestination(origin);
    setPickTarget(null);
  }

  function applyTimePreset(hour, minute) {
    const base = departure ? new Date(departure) : new Date();
    const valid = Number.isNaN(base.getTime()) ? new Date() : base;
    valid.setHours(hour, minute, 0, 0);
    setDeparture(toLocalDatetimeInput(valid));
  }

  // Bấm bản đồ: đặt điểm ngay theo tọa độ, rồi hỏi backend tên địa điểm
  async function handleMapClick({ lat, lng }) {
    if (!pickTarget) return;
    const setPlace = pickTarget === "origin" ? setOrigin : setDestination;
    const place = { name: `${lat.toFixed(5)}, ${lng.toFixed(5)}`, lat, lng };
    setPlace(place);
    setPickTarget(null);
    try {
      const found = await reversePlace(lat, lng);
      if (found?.name) setPlace({ ...place, name: found.name, display_name: found.display_name });
    } catch {
      // Không có tên thì giữ tọa độ
    }
  }

  // Gửi dữ liệu React → FastAPI → OSRM
  async function handleSubmit(event) {
    event.preventDefault();
    setMessage("");

    if (!origin || !destination) {
      setMessage("Hãy chọn đủ điểm xuất phát và điểm đến (tìm theo tên hoặc bấm lên bản đồ).");
      return;
    }

    if (Math.abs(origin.lat - destination.lat) < 1e-5 && Math.abs(origin.lng - destination.lng) < 1e-5) {
      setMessage("Điểm xuất phát và điểm đến phải khác nhau.");
      return;
    }

    const originPoint = { lat: origin.lat, lng: origin.lng };
    const destinationPoint = { lat: destination.lat, lng: destination.lng };

    if (!departure) {
      setMessage("Vui lòng chọn thời gian khởi hành.");
      return;
    }

    setRoutes([]);
    setRecommendedRouteId(null);

    try {
      const data = await compareRoutesMutation.mutateAsync({
        origin: originPoint,
        destination: destinationPoint,
        departure_time: new Date(departure).toISOString(),
      });

      if (!Array.isArray(data.candidate_routes) || data.candidate_routes.length === 0) {
        throw new Error("API không trả về tuyến đường.");
      }

      if (!data.candidate_routes.some((route) => route.route_id === data.recommended_route_id)) {
        throw new Error("API không trả về tuyến đề xuất hợp lệ.");
      }

      setRoutes(data.candidate_routes);
      setRecommendedRouteId(data.recommended_route_id);
      setSelectedRouteId(data.recommended_route_id);

      const entry = {
        id: `${origin.lat.toFixed(4)},${origin.lng.toFixed(4)}->${destination.lat.toFixed(4)},${destination.lng.toFixed(4)}`,
        origin,
        destination,
      };
      const nextRecent = [entry, ...recentRoutes.filter((r) => r.id !== entry.id)].slice(0, 4);
      setRecentRoutes(nextRecent);
      try {
        localStorage.setItem(RECENT_KEY, JSON.stringify(nextRecent));
      } catch {
        // ignore storage quota errors
      }

      setScreen(2);
    } catch (error) {
      setMessage("Không lấy được dữ liệu tuyến đường: " + error.message);
    }
  }

  function startOver() {
    setMessage("");
    setTripError("");
    setRoutes([]);
    setRecommendedRouteId(null);
    setScreen(1);
  }

  async function dispatchRecommendedTrip() {
    if (!origin || !destination || !recommendedRoute) return;
    setTripError("");
    try {
      const startMs = Date.parse(departure) || Date.now();
      const deadlineIso = new Date(
        Math.max(Date.now(), startMs) + (Number(recommendedRoute.predicted_duration_min || 30) + 10) * 60_000,
      ).toISOString();
      const trip = await createTripMutation.mutateAsync({
        vehicle_id: "TRUCK_01",
        depot: { lat: Number(origin.lat), lng: Number(origin.lng) },
        stops: [
          {
            order_id: `ORD_${Date.now().toString().slice(-4)}`,
            lat: Number(destination.lat),
            lng: Number(destination.lng),
            deadline: deadlineIso,
          },
        ],
      });
      onOpenTrip?.(trip.trip_id);
    } catch (e) {
      setTripError(e.message);
    }
  }

  return (
    <div className="space-y-6">
      <Steps screen={screen} />

      {/* MÀN HÌNH 1 */}
      {screen === 1 && (
        <>
          <PageHeader
            eyebrow="Điều phối tuyến · OSRM + ML"
            title="Lập kế hoạch chuyến đi"
            description="Chọn điểm xuất phát, điểm đến và giờ khởi hành để dự báo ETA từng tuyến."
          />

          <div className="grid gap-6 lg:grid-cols-[400px_1fr]">
            <Card className="self-start shadow-xs">
              <CardHeader>
                <CardTitle>Thông số lộ trình</CardTitle>
                <CardDescription>Tìm địa điểm theo tên hoặc bấm “Chọn trên bản đồ”.</CardDescription>
              </CardHeader>
              <CardContent>
                <form id="trip-form" className="grid gap-4" onSubmit={handleSubmit}>
                  <PlacePicker
                    id="origin"
                    label="Điểm xuất phát"
                    value={origin}
                    onChange={setOrigin}
                    markerClassName="bg-[#1d4ed8]"
                    picking={pickTarget === "origin"}
                    onTogglePick={() => setPickTarget(pickTarget === "origin" ? null : "origin")}
                  />

                  <div className="flex items-center gap-2">
                    <div className="bg-border h-px flex-1" />
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="h-7 gap-1.5 rounded-full px-3 text-xs"
                      onClick={swapPlaces}
                      title="Đảo điểm xuất phát và điểm đến"
                    >
                      <ArrowUpDown className="size-3.5" />
                      Đảo chiều
                    </Button>
                    <div className="bg-border h-px flex-1" />
                  </div>

                  <PlacePicker
                    id="destination"
                    label="Điểm đến"
                    value={destination}
                    onChange={setDestination}
                    markerClassName="bg-[#15803d]"
                    picking={pickTarget === "destination"}
                    onTogglePick={() => setPickTarget(pickTarget === "destination" ? null : "destination")}
                  />

                  <div className="grid gap-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-muted-foreground text-xs font-medium">Điểm mẫu tại TP.HCM:</p>
                      <div className="bg-muted flex rounded-md p-0.5 text-[11px]">
                        <button
                          type="button"
                          onClick={() => setPresetTarget("origin")}
                          className={cn(
                            "rounded px-2 py-0.5 font-medium transition-colors",
                            presetTarget === "origin" ? "bg-card text-foreground shadow-xs" : "text-muted-foreground",
                          )}
                        >
                          Điểm đi
                        </button>
                        <button
                          type="button"
                          onClick={() => setPresetTarget("destination")}
                          className={cn(
                            "rounded px-2 py-0.5 font-medium transition-colors",
                            presetTarget === "destination"
                              ? "bg-card text-foreground shadow-xs"
                              : "text-muted-foreground",
                          )}
                        >
                          Điểm đến
                        </button>
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {PRESETS.map((place) => (
                        <Button
                          key={place.name}
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-7 text-xs"
                          onClick={() => (presetTarget === "origin" ? setOrigin(place) : setDestination(place))}
                        >
                          {place.name}
                        </Button>
                      ))}
                    </div>
                  </div>

                  <div className="grid gap-2">
                    <Field
                      id="departure"
                      label="Thời gian khởi hành"
                      type="datetime-local"
                      value={departure}
                      onChange={(e) => setDeparture(e.target.value)}
                    />
                    <div className="flex flex-wrap gap-1.5">
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        className="h-6 px-2 text-[11px]"
                        onClick={() => setDeparture(toLocalDatetimeInput(new Date()))}
                      >
                        Hiện tại
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        className="h-6 px-2 text-[11px]"
                        onClick={() => applyTimePreset(8, 0)}
                      >
                        Cao điểm sáng (08:00)
                      </Button>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        className="h-6 px-2 text-[11px]"
                        onClick={() => applyTimePreset(17, 30)}
                      >
                        Cao điểm chiều (17:30)
                      </Button>
                    </div>
                  </div>

                  <ErrorAlert title="Chưa tìm được tuyến">{message}</ErrorAlert>
                  {recentRoutes.length > 0 && (
                    <div className="grid gap-1.5 border-t pt-3">
                      <p className="text-muted-foreground text-xs font-medium">Tìm kiếm gần đây:</p>
                      <div className="grid gap-1.5">
                        {recentRoutes.map((item) => (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() => {
                              setOrigin(item.origin);
                              setDestination(item.destination);
                            }}
                            className="bg-muted/40 hover:bg-accent flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-left text-xs transition-colors"
                          >
                            <span className="truncate font-medium">
                              {item.origin?.name} → {item.destination?.name}
                            </span>
                            <ArrowRight className="text-muted-foreground size-3 shrink-0" />
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </form>
              </CardContent>
              <CardFooter>
                <Button type="submit" form="trip-form" className="w-full" size="lg" disabled={loading}>
                  {loading ? (
                    <>
                      <Loader2 className="animate-spin" />
                      Đang lấy tuyến từ OSRM...
                    </>
                  ) : (
                    <>
                      Tìm và so sánh tuyến đường
                      <ArrowRight />
                    </>
                  )}
                </Button>
              </CardFooter>
            </Card>

            <MapPreview
              origin={origin}
              destination={destination}
              onMapClick={pickTarget ? handleMapClick : undefined}
              pickHint={
                pickTarget === "origin"
                  ? "Bấm lên bản đồ để chọn điểm xuất phát"
                  : pickTarget === "destination"
                    ? "Bấm lên bản đồ để chọn điểm đến"
                    : null
              }
              className={pickTarget ? "cursor-crosshair ring-primary/30 ring-2" : undefined}
            />
          </div>
        </>
      )}

      {/* MÀN HÌNH 2 */}
      {screen === 2 && (
        <>
          <PageHeader
            eyebrow="So sánh tuyến · OSRM & Random Forest"
            title="So sánh các tuyến ứng viên"
            description={
              <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="text-foreground font-medium">
                  {origin?.name} → {destination?.name}
                </span>
                <span className="text-muted-foreground/60">·</span>
                <span className="inline-flex items-center gap-1 font-mono text-xs">
                  <CalendarClock className="size-3.5" />
                  {departure.replace("T", " ")}
                </span>
              </span>
            }
            actions={
              <Button variant="outline" onClick={() => setScreen(1)}>
                <ArrowLeft />
                Quay lại nhập liệu
              </Button>
            }
          />

          <div className="grid gap-6 lg:grid-cols-[1fr_400px]">
            <MapPreview
              routes={routes}
              recommendedRouteId={recommendedRouteId}
              selectedRouteId={selectedRouteId}
              onSelectRoute={setSelectedRouteId}
            />

            <Card className="shadow-xs">
              <CardHeader>
                <CardTitle>Các tuyến ứng viên ({routes.length})</CardTitle>
                <CardDescription>
                  Đang xem: Tuyến {selectedRouteId || "—"}
                  {selectedRouteId === recommendedRouteId ? " (tuyến đề xuất)" : " (tuyến thay thế)"}
                </CardDescription>
              </CardHeader>

              <CardContent className="grid gap-3">
                {routes.map((route) => {
                  const isBest = route.route_id === recommendedRouteId;
                  const isSelected = route.route_id === selectedRouteId;
                  const deltaMin = recommendedRoute
                    ? route.predicted_duration_min - recommendedRoute.predicted_duration_min
                    : 0;
                  const arrivalClock = computeArrivalClock(departure, route.predicted_duration_min);
                  const avgSpeed =
                    route.predicted_duration_min > 0
                      ? (route.distance_km / (route.predicted_duration_min / 60)).toFixed(0)
                      : null;

                  return (
                    <button
                      key={route.route_id}
                      type="button"
                      onClick={() => setSelectedRouteId(route.route_id)}
                      aria-pressed={isSelected}
                      className={cn(
                        "hover:bg-accent/60 focus-visible:ring-ring/50 rounded-xl border p-4 text-left transition-all outline-none focus-visible:ring-[3px]",
                        isSelected && "border-primary ring-primary/20 ring-2",
                        isBest && "bg-primary/5",
                      )}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-2 font-semibold">
                          <span
                            className="size-3 rounded-full"
                            style={{ background: routeColor(route.route_id, routes, recommendedRouteId) }}
                          />
                          Tuyến {route.route_id}
                        </span>
                        <span className="flex flex-wrap justify-end gap-1">
                          {route.candidate_type === "via_point" && (
                            <Badge variant="outline" title="Tuyến OSRM đi qua một điểm trung gian để có thêm lựa chọn">
                              Tuyến vòng
                            </Badge>
                          )}
                          {!isBest && deltaMin > 0.1 && (
                            <Badge variant="warning" className="font-mono">
                              +{formatNumber(deltaMin)} phút
                            </Badge>
                          )}
                          {isBest && <Badge>Đề xuất</Badge>}
                        </span>
                      </div>

                      <div className="mt-3 flex items-end justify-between gap-2">
                        <div className="text-muted-foreground flex flex-wrap items-center gap-2 text-xs">
                          <span className="font-medium text-foreground">{formatNumber(route.distance_km)} km</span>
                          {avgSpeed && (
                            <span className="inline-flex items-center gap-1 font-mono">
                              <Gauge className="size-3" />~{avgSpeed} km/h
                            </span>
                          )}
                          {arrivalClock && <span className="font-mono">· Đến {arrivalClock}</span>}
                        </div>
                        <span className="text-2xl font-bold tracking-tight tabular-nums">
                          {formatNumber(route.predicted_duration_min)}{" "}
                          <span className="text-muted-foreground text-xs font-normal">phút</span>
                        </span>
                      </div>

                      {usesML && (
                        <p className="text-muted-foreground mt-1.5 text-right font-mono text-[11px]">
                          OSRM cơ sở: {formatNumber(route.osrm_duration_min)} phút
                        </p>
                      )}
                    </button>
                  );
                })}

                <div className="bg-muted/60 text-muted-foreground flex items-start gap-2 rounded-xl border p-3 text-xs">
                  <SourceBadge usesML={usesML} />
                  <span>
                    {usesML
                      ? "Tuyến thực tế từ OSRM. Thời gian là dự báo của mô hình ML (Random Forest) theo giờ khởi hành."
                      : "Tuyến thực tế từ OSRM. Mô hình ML chưa sẵn sàng nên thời gian là ước tính OSRM."}
                  </span>
                </div>
              </CardContent>

              <CardFooter>
                <Button className="w-full" size="lg" onClick={() => setScreen(3)} disabled={!recommendedRoute}>
                  Xem tuyến được đề xuất
                  <ArrowRight />
                </Button>
              </CardFooter>
            </Card>
          </div>
        </>
      )}

      {/* MÀN HÌNH 3 */}
      {screen === 3 && recommendedRoute && (
        <>
          <PageHeader
            eyebrow="Đề xuất điều phối · Tuyến tối ưu"
            title="Tuyến đường được đề xuất"
            description={
              usesML
                ? "Dựa trên thời gian dự báo ML thấp nhất trong các tuyến khả dụng."
                : "Dựa trên thời gian OSRM ước tính thấp nhất trong các tuyến khả dụng."
            }
            actions={
              <>
                <Button variant="outline" onClick={() => setScreen(2)} className="no-print">
                  <ArrowLeft />
                  Quay lại so sánh
                </Button>
                <Button variant="outline" onClick={() => window.print()} className="no-print">
                  <Printer className="size-4" />
                  In lệnh điều xe
                </Button>
                <Button onClick={startOver} className="no-print">
                  <RotateCcw />
                  Tạo chuyến đi mới
                </Button>
              </>
            }
          />

          <div className="grid gap-6 lg:grid-cols-[400px_1fr]">
            <Card className="border-primary/25 self-start shadow-xs">
              <CardHeader>
                <Badge variant="success" className="mb-2">
                  <CheckCircle2 />
                  {usesML ? "Tuyến nhanh nhất theo dự báo ML" : "Tuyến nhanh nhất theo OSRM"}
                </Badge>
                <CardDescription className="font-mono text-xs uppercase">
                  Tuyến {recommendedRoute.route_id}
                </CardDescription>
                <CardTitle className="text-primary text-5xl font-bold tracking-tight tabular-nums">
                  {formatNumber(recommendedRoute.predicted_duration_min)}
                  <span className="text-muted-foreground ml-2 text-xl font-medium">phút</span>
                </CardTitle>
                <CardDescription>
                  {usesML
                    ? `Dự báo ML · OSRM ước tính ${formatNumber(recommendedRoute.osrm_duration_min)} phút`
                    : "Thời gian ước tính từ OSRM"}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <dl className="bg-muted/60 grid grid-cols-2 gap-4 rounded-xl border p-4 text-sm">
                  <div className="space-y-1">
                    <dt className="text-muted-foreground flex items-center gap-1 text-xs">
                      <RouteIcon className="size-3.5" /> Quãng đường
                    </dt>
                    <dd className="font-semibold tabular-nums">{formatNumber(recommendedRoute.distance_km)} km</dd>
                  </div>
                  <div className="space-y-1">
                    <dt className="text-muted-foreground flex items-center gap-1 text-xs">
                      <Clock3 className="size-3.5" /> Dự kiến đến
                    </dt>
                    <dd className="font-mono font-semibold tabular-nums">
                      {computeArrivalClock(departure, recommendedRoute.predicted_duration_min) || "—"}
                    </dd>
                  </div>
                  <div className="col-span-2 space-y-1 border-t pt-3">
                    <dt className="text-muted-foreground flex items-center gap-1 text-xs">
                      <Flag className="size-3.5" /> Điểm đến
                    </dt>
                    <dd className="font-semibold">{destination?.name}</dd>
                  </div>
                </dl>
                <div className="mt-4 space-y-2">
                  <ErrorAlert title="Không tạo được chuyến">{tripError}</ErrorAlert>
                  <Button
                    type="button"
                    size="lg"
                    className="w-full"
                    disabled={creatingTrip}
                    onClick={dispatchRecommendedTrip}
                  >
                    {creatingTrip ? <Loader2 className="animate-spin" /> : <Truck />}
                    {creatingTrip ? "Đang tạo chuyến…" : "Tạo chuyến & Theo dõi GPS"}
                  </Button>
                </div>
              </CardContent>
            </Card>

            <MapPreview
              routes={routes}
              recommendedRouteId={recommendedRouteId}
              selectedRouteId={recommendedRouteId}
              onlyRecommended
            />
          </div>

          <Card className="gap-4 shadow-xs">
            <CardHeader>
              <CardTitle>So sánh nhanh các tuyến</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
              {routes.map((route) => {
                const isBest = route.route_id === recommendedRouteId;
                return (
                  <div
                    key={route.route_id}
                    className={cn(
                      "flex items-center justify-between rounded-xl border px-4 py-3 text-sm",
                      isBest ? "border-success/40 bg-success/8 text-success font-medium" : "text-muted-foreground",
                    )}
                  >
                    <span>Tuyến {route.route_id}</span>
                    <span className="font-mono tabular-nums">
                      {formatNumber(route.predicted_duration_min)} phút · {formatNumber(route.distance_km)} km
                    </span>
                  </div>
                );
              })}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
