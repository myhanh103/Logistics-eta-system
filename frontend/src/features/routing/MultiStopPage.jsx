import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import {
  CheckCircle2,
  Clock3,
  Loader2,
  PackageOpen,
  Plus,
  Printer,
  Route as RouteIcon,
  Sparkles,
  Trash2,
  Truck,
  Warehouse,
} from "lucide-react";

import { optimizeMultiStop } from "./multiStopApi";
import { createTrip } from "@/features/tracking/trackingApi";
import LocationField from "@/features/places/LocationField";
import MultiStopMap from "./MultiStopMap";

const TIMELINE_PALETTE = [PALETTE.primary, PALETTE.neutral, PALETTE.skyBlue, PALETTE.disabled];

function RouteTimelineBar({ stops }) {
  if (!stops.length) return null;
  const totalEnd = stops[stops.length - 1].complete_s || 1;
  const segments = stops.reduce((acc, s, i) => {
    const prev = i > 0 ? stops[i - 1].complete_s : 0;
    const seconds = Math.max(s.complete_s - prev, 0);
    const width = (seconds / totalEnd) * 100;
    acc.push({ id: s.order_id, width, minutes: seconds / 60, color: TIMELINE_PALETTE[i % TIMELINE_PALETTE.length] });
    return acc;
  }, []);
  return (
    <div className="grid gap-2">
      <p className="text-sm font-medium">Dòng thời gian theo chặng</p>
      <div className="flex h-3.5 overflow-hidden rounded-full">
        {segments.map((seg) => (
          <div
            key={seg.id}
            title={`${seg.id} · ${seg.minutes.toFixed(1)} phút`}
            style={{ width: `${seg.width}%`, background: seg.color }}
          />
        ))}
      </div>
      <div className="text-muted-foreground flex flex-wrap gap-x-4 gap-y-1 text-xs">
        {segments.map((seg) => (
          <span key={seg.id} className="flex items-center gap-1.5">
            <span className="size-2 rounded-full" style={{ background: seg.color }} />
            {seg.id} · {seg.minutes.toFixed(1)} phút
          </span>
        ))}
      </div>
    </div>
  );
}
import { EmptyState, ErrorAlert, Field, PageHeader, StatCard } from "@/shared/common";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/shared/ui/card";
import { Separator } from "@/shared/ui/separator";
import { PALETTE } from "@/shared/palette";
import { cn } from "@/shared/utils";

const blank = () => ({
  order_id: `ORD_${Date.now().toString().slice(-5)}`,
  place: null,
  service_s: 300,
  deadline_s: "",
});

const DEPOT = { lat: 10.7698, lng: 106.7061, name: "Phường Sài Gòn" };
const SAMPLE_STOPS = [
  {
    order_id: "ORD_Q1",
    place: { lat: 10.7769, lng: 106.7009, name: "Phường Sài Gòn" },
    service_s: 300,
    deadline_s: "1800",
  },
  {
    order_id: "ORD_BT",
    place: { lat: 10.7948, lng: 106.7219, name: "Phường Thạnh Mỹ Tây" },
    service_s: 300,
    deadline_s: "3000",
  },
  {
    order_id: "ORD_Q3",
    place: { lat: 10.7843, lng: 106.688, name: "Phường Xuân Hòa" },
    service_s: 240,
    deadline_s: "",
  },
];

export default function MultiStopPage({ onOpenTrip }) {
  const [depot, setDepot] = useState(DEPOT);
  const [stops, setStops] = useState([blank(), { ...blank(), order_id: "ORD_02" }]);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [tripError, setTripError] = useState("");
  const optimizeMutation = useMutation({ mutationFn: optimizeMultiStop });
  const createTripMutation = useMutation({ mutationFn: createTrip });
  const loading = optimizeMutation.isPending;
  const creating = createTripMutation.isPending;

  async function startTrip() {
    setTripError("");
    try {
      const now = Date.now();
      const deadlineOf = Object.fromEntries(stops.map((s) => [s.order_id, s.deadline_s]));
      const trip = await createTripMutation.mutateAsync({
        vehicle_id: "TRUCK_01",
        depot: { lat: depot.lat, lng: depot.lng },
        stops: result.stops.map((s) => {
          const d = deadlineOf[s.order_id];
          return {
            order_id: s.order_id,
            lat: s.lat,
            lng: s.lng,
            deadline: d === "" || d == null ? null : new Date(now + Number(d) * 1000).toISOString(),
          };
        }),
      });
      onOpenTrip?.(trip.trip_id);
    } catch (e) {
      setTripError(e.message);
    }
  }

  useEffect(() => setResult(null), [stops, depot]);

  const update = (i, key, value) => setStops((old) => old.map((s, n) => (n === i ? { ...s, [key]: value } : s)));

  async function submit(e) {
    e.preventDefault();
    setError("");
    setResult(null);
    setTripError("");
    if (stops.length < 1) {
      setError("Cần ít nhất một điểm giao.");
      return;
    }
    if (!depot || stops.some((s) => !s.place)) {
      setError("Hãy chọn vị trí cho kho và mọi điểm giao.");
      return;
    }
    try {
      const payload = {
        depot: { lat: depot.lat, lng: depot.lng },
        delivery_points: stops.map((s) => ({
          order_id: s.order_id,
          lat: s.place.lat,
          lng: s.place.lng,
          service_s: Number(s.service_s) || 0,
          deadline_s: s.deadline_s === "" ? null : Number(s.deadline_s),
        })),
        return_to_depot: false,
        start_time_s: 0,
      };
      setResult(await optimizeMutation.mutateAsync(payload));
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Tối ưu đa điểm · VRP"
        title="Giao hàng nhiều điểm"
        description="Nhập kho xuất phát và các điểm giao để tối ưu thứ tự và thời gian hoàn thành."
        actions={
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setDepot(DEPOT);
              setStops(SAMPLE_STOPS);
            }}
          >
            Nạp mẫu 3 điểm TP.HCM
          </Button>
        }
      />

      <div className="grid items-start gap-6 lg:grid-cols-[430px_1fr]">
        <Card className="shadow-xs">
          <CardHeader>
            <CardTitle>Thông tin chuyến giao</CardTitle>
            <CardDescription>Gõ địa chỉ để có gợi ý, hoặc mở bản đồ để chọn.</CardDescription>
          </CardHeader>
          <CardContent>
            <form id="multistop-form" className="grid gap-5" onSubmit={submit}>
              <div className="bg-secondary grid gap-3 rounded-xl p-4">
                <LocationField id="depot-place" label="Kho xuất phát" value={depot} onChange={setDepot} />
              </div>

              <Separator />

              <div className="grid gap-3">
                <div className="flex items-center justify-between">
                  <p className="text-sm font-semibold">Điểm giao hàng ({stops.length})</p>
                  <Button type="button" variant="outline" size="sm" onClick={() => setStops([...stops, blank()])}>
                    <Plus />
                    Thêm điểm
                  </Button>
                </div>

                {stops.map((s, i) => (
                  <div key={s.order_id + i} className="bg-muted/40 grid gap-3 rounded-xl border p-4">
                    <div className="flex items-center justify-between gap-2">
                      <Badge variant="secondary" className="font-mono">
                        Điểm #{i + 1}
                      </Badge>
                      <div className="flex items-center gap-1">
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="text-destructive hover:text-destructive h-7 px-2 text-xs"
                          disabled={stops.length === 1}
                          onClick={() => setStops(stops.filter((_, n) => n !== i))}
                        >
                          <Trash2 />
                          Xóa
                        </Button>
                      </div>
                    </div>
                    <Field
                      id={`order-${i}`}
                      label="Mã đơn"
                      value={s.order_id}
                      onChange={(e) => update(i, "order_id", e.target.value)}
                      required
                    />
                    <LocationField
                      id={`place-${i}`}
                      label="Nơi giao"
                      value={s.place}
                      onChange={(place) => update(i, "place", place)}
                    />
                    <div className="grid grid-cols-2 gap-3">
                      <Field
                        id={`service-${i}`}
                        label="Thời gian dừng (giây)"
                        type="number"
                        min="0"
                        value={s.service_s}
                        onChange={(e) => update(i, "service_s", e.target.value)}
                      />
                      <Field
                        id={`deadline-${i}`}
                        label="Deadline (giây)"
                        type="number"
                        min="0"
                        placeholder="Không có"
                        value={s.deadline_s}
                        onChange={(e) => update(i, "deadline_s", e.target.value)}
                      />
                    </div>
                  </div>
                ))}
                <p className="text-muted-foreground text-xs">
                  Deadline tính bằng giây kể từ lúc xuất phát; bỏ trống nếu không có.
                </p>
              </div>

              <ErrorAlert title="Không tối ưu được">{error}</ErrorAlert>
            </form>
          </CardContent>
          <CardFooter>
            <Button type="submit" form="multistop-form" className="w-full" size="lg" disabled={loading}>
              {loading ? <Loader2 className="animate-spin" /> : <Sparkles />}
              {loading ? "Đang tối ưu…" : "Tối ưu thứ tự giao hàng"}
            </Button>
          </CardFooter>
        </Card>

        <div className="space-y-6">
          {result ? (
            <>
              <div className="grid gap-4 sm:grid-cols-2">
                <StatCard label="Tổng quãng đường" value={`${result.total_distance_km} km`} icon={RouteIcon} />
                <StatCard label="Tổng thời gian" value={`${result.total_duration_min} phút`} icon={Clock3} />
              </div>

              <Card className="shadow-xs">
                <CardHeader>
                  <CardTitle>Thứ tự giao tối ưu</CardTitle>
                  <CardDescription>
                    Nguồn: {result.source}. {result.selection_reason}
                  </CardDescription>
                  <CardAction>
                    <Badge variant="outline" className="font-mono">
                      {(result.stops || []).length} điểm
                    </Badge>
                  </CardAction>
                </CardHeader>
                <CardContent className="grid gap-6">
                  <ol className="relative space-y-3 pl-4 before:bg-border before:absolute before:top-3 before:bottom-3 before:left-[13px] before:w-px">
                    <li className="relative flex items-center gap-3">
                      <span className="bg-muted text-muted-foreground relative z-10 flex size-7 shrink-0 items-center justify-center rounded-full border text-xs">
                        <Warehouse className="size-3.5" />
                      </span>
                      <div className="bg-muted/50 flex flex-1 items-center justify-between rounded-lg border px-3.5 py-2 text-xs">
                        <span className="font-semibold">Kho xuất phát (Depot)</span>
                        <span className="text-muted-foreground font-mono">00:00</span>
                      </div>
                    </li>
                    {(result.stops || []).map((s, i) => (
                      <li key={s.order_id} className="relative flex items-center gap-3">
                        <span
                          className={cn(
                            "relative z-10 flex size-7 shrink-0 items-center justify-center rounded-full font-mono text-xs font-semibold text-background",
                            s.late ? "bg-destructive" : "bg-primary",
                          )}
                        >
                          {i + 1}
                        </span>
                        <div className="flex flex-1 flex-wrap items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-sm font-semibold">{s.order_id}</span>
                            {s.late ? (
                              <Badge variant="destructive">Trễ deadline</Badge>
                            ) : (
                              <Badge variant="success" className="hidden sm:inline-flex">
                                <CheckCircle2 /> Đúng hạn
                              </Badge>
                            )}
                          </div>
                          <span className="text-muted-foreground font-mono text-xs tabular-nums">
                            Đến {(s.arrival_s / 60).toFixed(1)}p · Xong {(s.complete_s / 60).toFixed(1)}p
                          </span>
                        </div>
                      </li>
                    ))}
                  </ol>
                  <RouteTimelineBar stops={result.stops || []} />
                  <MultiStopMap depot={depot} stops={result.stops || []} routeGeometry={result.geometry || null} />
                  <ErrorAlert title="Không tạo được chuyến">{tripError}</ErrorAlert>
                </CardContent>
                <CardFooter className="no-print flex-col items-stretch gap-2 border-t pt-4 sm:flex-row sm:items-center sm:justify-between">
                  <p className="text-muted-foreground text-xs">
                    Lưu chuyến theo thứ tự trên rồi mở ở trang “Theo dõi chuyến” để gửi GPS hoặc phát lại.
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <Button type="button" variant="outline" onClick={() => window.print()}>
                      <Printer className="size-4" />
                      In lệnh điều xe
                    </Button>
                    <Button onClick={startTrip} disabled={creating || !(result.stops || []).length}>
                      {creating ? <Loader2 className="animate-spin" /> : <Truck />}
                      {creating ? "Đang tạo chuyến…" : "Tạo chuyến và theo dõi"}
                    </Button>
                  </div>
                </CardFooter>
              </Card>
            </>
          ) : (
            <Card className="shadow-xs">
              <CardHeader>
                <CardTitle>Bản đồ điểm giao hàng</CardTitle>
                <CardDescription>Kho và các điểm giao bạn đã chọn.</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <MultiStopMap
                  depot={depot}
                  stops={stops.filter((s) => s.place).map((s) => ({ ...s, lat: s.place.lat, lng: s.place.lng }))}
                />
                <EmptyState icon={PackageOpen}>
                  Sau khi chọn xong các điểm, bấm “Tối ưu thứ tự giao hàng” để tính lộ trình VRP.
                </EmptyState>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
