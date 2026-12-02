import React, { useState } from "react";
import { Clock3, Loader2, PackageOpen, Plus, Route as RouteIcon, Sparkles, Trash2, Truck, Warehouse } from "lucide-react";

import { optimizeMultiStop } from "../services/multiStopApi";
import { createTrip } from "../services/trackingApi";
import MultiStopMap from "../components/MultiStopMap";
import { EmptyState, ErrorAlert, Field, PageHeader, StatCard } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";

const blank = () => ({
  order_id: `ORD_${Date.now().toString().slice(-5)}`,
  lat: "10.78",
  lng: "106.70",
  service_s: 300,
  deadline_s: "",
});

export default function MultiStopPage({ onOpenTrip }) {
  const [depot, setDepot] = useState({ lat: "10.7691", lng: "106.7064" });
  const [stops, setStops] = useState([blank(), { ...blank(), order_id: "ORD_02", lat: "10.7843", lng: "106.7064" }]);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [tripError, setTripError] = useState("");

  // Tạo chuyến theo thứ tự đã tối ưu; deadline (giây từ lúc xuất phát) đổi thành giờ thật tính từ bây giờ
  async function startTrip() {
    setCreating(true);
    setTripError("");
    try {
      const now = Date.now();
      const deadlineOf = Object.fromEntries(stops.map((s) => [s.order_id, s.deadline_s]));
      const trip = await createTrip({
        vehicle_id: "TRUCK_01",
        depot: { lat: Number(depot.lat), lng: Number(depot.lng) },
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
    } finally {
      setCreating(false);
    }
  }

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
    setLoading(true);
    try {
      const payload = {
        depot: { lat: Number(depot.lat), lng: Number(depot.lng) },
        delivery_points: stops.map((s) => ({
          order_id: s.order_id,
          lat: Number(s.lat),
          lng: Number(s.lng),
          service_s: Number(s.service_s) || 0,
          deadline_s: s.deadline_s === "" ? null : Number(s.deadline_s),
        })),
        return_to_depot: false,
        start_time_s: 0,
      };
      setResult(await optimizeMultiStop(payload));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Tuần 3 · Tối ưu tuyến"
        title="Giao hàng nhiều điểm"
        description="Nhập kho xuất phát và các điểm giao để backend tối ưu thứ tự."
      />

      <div className="grid items-start gap-6 lg:grid-cols-[420px_1fr]">
        <Card>
          <CardHeader>
            <CardTitle>Thông tin chuyến giao</CardTitle>
            <CardDescription>Tọa độ theo độ thập phân (WGS84).</CardDescription>
          </CardHeader>
          <CardContent>
            <form id="multistop-form" className="grid gap-6" onSubmit={submit}>
              <div className="grid gap-3">
                <p className="flex items-center gap-2 text-sm font-medium">
                  <Warehouse className="text-muted-foreground size-4" /> Kho xuất phát
                </p>
                <div className="grid grid-cols-2 gap-3">
                  <Field
                    id="depot-lat"
                    label="Latitude"
                    type="number"
                    step="any"
                    value={depot.lat}
                    onChange={(e) => setDepot({ ...depot, lat: e.target.value })}
                    required
                  />
                  <Field
                    id="depot-lng"
                    label="Longitude"
                    type="number"
                    step="any"
                    value={depot.lng}
                    onChange={(e) => setDepot({ ...depot, lng: e.target.value })}
                    required
                  />
                </div>
              </div>

              <Separator />

              <div className="grid gap-3">
                <div className="flex items-center justify-between">
                  <p className="text-sm font-medium">Điểm giao hàng ({stops.length})</p>
                  <Button type="button" variant="outline" size="sm" onClick={() => setStops([...stops, blank()])}>
                    <Plus />
                    Thêm điểm
                  </Button>
                </div>

                {stops.map((s, i) => (
                  <div key={s.order_id + i} className="bg-muted/40 grid gap-3 rounded-lg border p-4">
                    <div className="flex items-center justify-between">
                      <Badge variant="secondary">Điểm {i + 1}</Badge>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="text-destructive hover:text-destructive"
                        disabled={stops.length === 1}
                        onClick={() => setStops(stops.filter((_, n) => n !== i))}
                      >
                        <Trash2 />
                        Xóa
                      </Button>
                    </div>
                    <Field
                      id={`order-${i}`}
                      label="Mã đơn"
                      value={s.order_id}
                      onChange={(e) => update(i, "order_id", e.target.value)}
                      required
                    />
                    <div className="grid grid-cols-2 gap-3">
                      <Field
                        id={`lat-${i}`}
                        label="Latitude"
                        type="number"
                        step="any"
                        value={s.lat}
                        onChange={(e) => update(i, "lat", e.target.value)}
                        required
                      />
                      <Field
                        id={`lng-${i}`}
                        label="Longitude"
                        type="number"
                        step="any"
                        value={s.lng}
                        onChange={(e) => update(i, "lng", e.target.value)}
                        required
                      />
                    </div>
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

              <Card>
                <CardHeader>
                  <CardTitle>Thứ tự giao tối ưu</CardTitle>
                  <CardDescription>
                    Nguồn: {result.source}. {result.selection_reason}
                  </CardDescription>
                  <CardAction>
                    <Badge variant="outline">{(result.stops || []).length} điểm</Badge>
                  </CardAction>
                </CardHeader>
                <CardContent className="grid gap-6">
                  <ol className="relative grid gap-3">
                    {(result.stops || []).map((s, i) => (
                      <li key={s.order_id} className="flex items-start gap-3">
                        <span className="bg-primary text-primary-foreground flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold">
                          {i + 1}
                        </span>
                        <div className="flex flex-1 flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2">
                          <span className="font-medium">{s.order_id}</span>
                          <span className="text-muted-foreground text-sm tabular-nums">
                            Đến {(s.arrival_s / 60).toFixed(1)} phút · Xong {(s.complete_s / 60).toFixed(1)} phút
                          </span>
                          {s.late && <Badge variant="destructive">Trễ deadline</Badge>}
                        </div>
                      </li>
                    ))}
                  </ol>
                  <MultiStopMap depot={depot} stops={result.stops || []} />
                  <ErrorAlert title="Không tạo được chuyến">{tripError}</ErrorAlert>
                </CardContent>
                <CardFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center sm:justify-between">
                  <p className="text-muted-foreground text-xs">
                    Lưu chuyến theo thứ tự trên rồi mở ở trang “Theo dõi chuyến” để gửi GPS hoặc phát lại.
                  </p>
                  <Button onClick={startTrip} disabled={creating || !(result.stops || []).length}>
                    {creating ? <Loader2 className="animate-spin" /> : <Truck />}
                    {creating ? "Đang tạo chuyến…" : "Tạo chuyến và theo dõi"}
                  </Button>
                </CardFooter>
              </Card>
            </>
          ) : (
            <Card>
              <CardHeader>
                <CardTitle>Kết quả tối ưu</CardTitle>
              </CardHeader>
              <CardContent>
                <EmptyState icon={PackageOpen}>
                  Chưa có kết quả. Nhập các điểm giao và chọn “Tối ưu thứ tự giao hàng”.
                </EmptyState>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
