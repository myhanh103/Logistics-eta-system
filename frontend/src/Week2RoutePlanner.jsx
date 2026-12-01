import React, { useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BrainCircuit,
  CalendarClock,
  CheckCircle2,
  Clock3,
  Flag,
  Loader2,
  MapPin,
  RotateCcw,
  Route as RouteIcon,
} from "lucide-react";

import { compareRoutes } from "./services/routesApi";
import { reversePlace } from "./services/geocodeApi";
import RouteMap from "./components/RouteMap";
import PlacePicker from "./components/PlacePicker";
import { ErrorAlert, Field, MapFrame, PageHeader } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { routeColor } from "@/lib/routeColors";

// Điểm mẫu để demo nhanh. Có thể tìm địa điểm bất kỳ hoặc bấm lên bản đồ.
const PRESETS = [
  { name: "Chợ Bến Thành, Quận 1", lat: 10.773233, lng: 106.697935 },
  { name: "Landmark 81, Bình Thạnh", lat: 10.79482, lng: 106.72195 },
];

const STEPS = ["Nhập chuyến đi", "So sánh tuyến", "Đề xuất"];

const formatNumber = (value) => Number(value).toLocaleString("vi-VN");

function Steps({ screen }) {
  return (
    <ol className="flex flex-wrap items-center gap-2 text-sm">
      {STEPS.map((name, index) => {
        const step = index + 1;
        const done = screen > step;
        const active = screen === step;
        return (
          <li key={name} className="flex items-center gap-2">
            <span
              className={cn(
                "flex items-center gap-2 rounded-full border px-3 py-1 font-medium whitespace-nowrap transition-colors",
                active && "border-primary bg-primary text-primary-foreground",
                done && "border-primary/30 bg-primary/5 text-primary",
                !active && !done && "text-muted-foreground"
              )}
            >
              {done ? (
                <CheckCircle2 className="size-4" />
              ) : (
                <span className="font-mono text-xs">{String(step).padStart(2, "0")}</span>
              )}
              {name}
            </span>
            {step < STEPS.length && <span aria-hidden className="bg-border hidden h-px w-6 sm:block" />}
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
  const visibleRoutes = onlyRecommended
    ? routes.filter((route) => route.route_id === recommendedRouteId)
    : routes;

  return (
    <MapFrame className={cn("h-[420px] lg:h-full lg:min-h-[480px]", className)}>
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
          <Badge className="shadow-md">{pickHint}</Badge>
        </div>
      )}
      <div className="pointer-events-none absolute top-3 left-14 z-[400] flex flex-wrap gap-2">
        <Badge variant="outline" className="bg-background/90 shadow-sm backdrop-blur">
          <MapPin />
          Khu vực tìm đường tại TP.HCM
        </Badge>
      </div>
      <div className="pointer-events-none absolute bottom-3 left-3 z-[400]">
        <Badge variant="outline" className="bg-background/90 text-muted-foreground shadow-sm backdrop-blur">
          {visibleRoutes.length > 0
            ? "Tuyến đường từ OSRM · chưa có GPS realtime"
            : "Bản đồ OpenStreetMap · chưa tìm tuyến"}
        </Badge>
      </div>
      {visibleRoutes.length > 1 && (
        <div className="bg-background/90 absolute top-3 right-3 z-[400] flex flex-col gap-1 rounded-md border px-3 py-2 text-xs shadow-sm backdrop-blur">
          {visibleRoutes.map((route) => {
            const color = routeColor(route.route_id, routes, recommendedRouteId);
            const isBest = route.route_id === recommendedRouteId;
            return (
              <span key={route.route_id} className="flex items-center gap-2">
                <span
                  className="w-5 rounded-full"
                  style={
                    isBest
                      ? { height: 4, background: color }
                      : { height: 0, borderTop: `2px dashed ${color}` }
                  }
                />
                Tuyến {route.route_id}
                {isBest ? " (đề xuất)" : ""}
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

export default function Week2RoutePlanner() {
  const [screen, setScreen] = useState(1);

  // Địa điểm: { name, lat, lng, display_name? }
  const [origin, setOrigin] = useState(PRESETS[0]);
  const [destination, setDestination] = useState(PRESETS[1]);
  // Điểm sẽ được đặt khi bấm lên bản đồ: "origin" | "destination" | null
  const [pickTarget, setPickTarget] = useState(null);
  const [departure, setDeparture] = useState("2026-10-30T08:00");

  // Dữ liệu thực tế nhận từ FastAPI
  const [routes, setRoutes] = useState([]);
  const [recommendedRouteId, setRecommendedRouteId] = useState(null);
  const [selectedRouteId, setSelectedRouteId] = useState(null);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");

  // Backend trả prediction_source = "ml_random_forest" khi model ML dự báo được,
  // "osrm_fallback_not_ml" khi model chưa sẵn sàng.
  const usesML =
    routes.length > 0 && routes.every((route) => route.prediction_source === "ml_random_forest");

  const recommendedRoute = routes.find((route) => route.route_id === recommendedRouteId);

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

    setLoading(true);
    setRoutes([]);
    setRecommendedRouteId(null);

    try {
      const data = await compareRoutes({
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
      setScreen(2);
    } catch (error) {
      setMessage("Không lấy được dữ liệu tuyến đường: " + error.message);
    } finally {
      setLoading(false);
    }
  }

  function startOver() {
    setMessage("");
    setRoutes([]);
    setRecommendedRouteId(null);
    setScreen(1);
  }

  return (
    <div className="space-y-6">
      <Steps screen={screen} />

      {/* MÀN HÌNH 1 */}
      {screen === 1 && (
        <>
          <PageHeader
            eyebrow="Tuần 1-2 · Lập kế hoạch"
            title="Lập kế hoạch chuyến đi"
            description="Nhập thông tin chuyến hàng để tìm tuyến đường phù hợp."
          />

          <div className="grid gap-6 lg:grid-cols-[380px_1fr]">
            <Card className="self-start">
              <CardHeader>
                <CardTitle>Thông tin chuyến đi</CardTitle>
                <CardDescription>
                  Tìm địa điểm theo tên hoặc bấm “Chọn trên bản đồ”.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form id="trip-form" className="grid gap-5" onSubmit={handleSubmit}>
                  <PlacePicker
                    id="origin"
                    label="Điểm xuất phát"
                    value={origin}
                    onChange={setOrigin}
                    markerClassName="bg-[#1d4ed8]"
                    picking={pickTarget === "origin"}
                    onTogglePick={() => setPickTarget(pickTarget === "origin" ? null : "origin")}
                  />
                  <PlacePicker
                    id="destination"
                    label="Điểm đến"
                    value={destination}
                    onChange={setDestination}
                    markerClassName="bg-[#15803d]"
                    picking={pickTarget === "destination"}
                    onTogglePick={() =>
                      setPickTarget(pickTarget === "destination" ? null : "destination")
                    }
                  />
                  <div className="grid gap-2">
                    <p className="text-muted-foreground text-xs">Điểm mẫu (bấm để điền nhanh):</p>
                    <div className="flex flex-wrap gap-1.5">
                      {PRESETS.map((place) => (
                        <Button
                          key={place.name}
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-7 text-xs"
                          onClick={() => (origin ? setDestination(place) : setOrigin(place))}
                        >
                          {place.name}
                        </Button>
                      ))}
                    </div>
                  </div>
                  <Field
                    id="departure"
                    label="Thời gian khởi hành"
                    type="datetime-local"
                    value={departure}
                    onChange={(e) => setDeparture(e.target.value)}
                    hint="ETA được dự báo theo giờ khởi hành này."
                  />
                  <ErrorAlert title="Chưa tìm được tuyến">{message}</ErrorAlert>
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
            eyebrow="Bước 2 · So sánh"
            title="So sánh tuyến đường"
            description={
              <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span>
                  {origin?.name} → {destination?.name}
                </span>
                <span className="text-muted-foreground/60">·</span>
                <span className="inline-flex items-center gap-1">
                  <CalendarClock className="size-4" />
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

          <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
            <MapPreview
              routes={routes}
              recommendedRouteId={recommendedRouteId}
              selectedRouteId={selectedRouteId}
              onSelectRoute={setSelectedRouteId}
            />

            <Card>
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
                  return (
                    <button
                      key={route.route_id}
                      type="button"
                      onClick={() => setSelectedRouteId(route.route_id)}
                      aria-pressed={isSelected}
                      className={cn(
                        "hover:bg-accent/60 focus-visible:ring-ring/50 rounded-lg border p-4 text-left transition-all outline-none focus-visible:ring-[3px]",
                        isSelected && "border-primary ring-primary/20 ring-2",
                        isBest && "bg-primary/5"
                      )}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex items-center gap-2 font-medium">
                          <span
                            className="size-3 rounded-full"
                            style={{ background: routeColor(route.route_id, routes, recommendedRouteId) }}
                          />
                          Tuyến {route.route_id}
                        </span>
                        <span className="flex gap-1">
                          {route.candidate_type === "via_point" && (
                            <Badge variant="outline" title="Tuyến OSRM đi qua một điểm trung gian để có thêm lựa chọn">
                              Tuyến vòng
                            </Badge>
                          )}
                          {isBest && <Badge>Đề xuất</Badge>}
                        </span>
                      </div>
                      <div className="mt-3 flex items-end justify-between">
                        <span className="text-muted-foreground text-sm">{formatNumber(route.distance_km)} km</span>
                        <span className="text-xl font-semibold tabular-nums">
                          {formatNumber(route.predicted_duration_min)}{" "}
                          <span className="text-muted-foreground text-sm font-normal">phút</span>
                        </span>
                      </div>
                      {usesML && (
                        <p className="text-muted-foreground mt-1 text-right text-xs">
                          OSRM: {formatNumber(route.osrm_duration_min)} phút
                        </p>
                      )}
                    </button>
                  );
                })}

                <div className="bg-muted/60 text-muted-foreground flex items-start gap-2 rounded-lg p-3 text-xs">
                  <SourceBadge usesML={usesML} />
                  <span>
                    {usesML
                      ? "Tuyến thực tế từ OSRM. Thời gian là dự báo của mô hình ML (Random Forest) theo giờ khởi hành đã chọn."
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
            eyebrow="Bước 3 · Đề xuất"
            title="Tuyến đường được đề xuất"
            description={
              usesML
                ? "Dựa trên thời gian dự báo ML thấp nhất trong các tuyến khả dụng."
                : "Dựa trên thời gian OSRM ước tính thấp nhất trong các tuyến khả dụng."
            }
            actions={
              <>
                <Button variant="outline" onClick={() => setScreen(2)}>
                  <ArrowLeft />
                  Quay lại so sánh
                </Button>
                <Button onClick={startOver}>
                  <RotateCcw />
                  Tạo chuyến đi mới
                </Button>
              </>
            }
          />

          <div className="grid gap-6 lg:grid-cols-[380px_1fr]">
            <Card className="self-start">
              <CardHeader>
                <Badge variant="success" className="mb-2">
                  <CheckCircle2 />
                  {usesML ? "Tuyến nhanh nhất theo dự báo ML" : "Tuyến nhanh nhất theo OSRM"}
                </Badge>
                <CardDescription>Tuyến {recommendedRoute.route_id}</CardDescription>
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
                <dl className="bg-muted/60 grid grid-cols-2 gap-4 rounded-lg p-4 text-sm">
                  <div className="space-y-1">
                    <dt className="text-muted-foreground flex items-center gap-1">
                      <RouteIcon className="size-3.5" /> Quãng đường
                    </dt>
                    <dd className="font-semibold">{formatNumber(recommendedRoute.distance_km)} km</dd>
                  </div>
                  <div className="space-y-1">
                    <dt className="text-muted-foreground flex items-center gap-1">
                      <Flag className="size-3.5" /> Điểm đến
                    </dt>
                    <dd className="font-semibold">{destination?.name}</dd>
                  </div>
                </dl>
              </CardContent>
            </Card>

            <MapPreview
              routes={routes}
              recommendedRouteId={recommendedRouteId}
              selectedRouteId={recommendedRouteId}
            />
          </div>

          <Card className="gap-4">
            <CardHeader>
              <CardTitle>So sánh nhanh</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {routes.map((route) => {
                const isBest = route.route_id === recommendedRouteId;
                return (
                  <div
                    key={route.route_id}
                    className={cn(
                      "flex items-center justify-between rounded-lg border px-4 py-3 text-sm",
                      isBest ? "border-success/40 bg-success/5 text-success" : "text-muted-foreground"
                    )}
                  >
                    <span className="font-medium">Tuyến {route.route_id}</span>
                    <span className="tabular-nums">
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
