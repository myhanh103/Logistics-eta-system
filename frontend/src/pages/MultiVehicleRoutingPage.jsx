import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, PackageSearch, RefreshCw, Split, XCircle } from "lucide-react";

import { listOrders } from "@/services/ordersApi";
import { listShippers } from "@/services/shipperManagementApi";
import { planMultiVehicleRoutes } from "@/services/vrpApi";
import { EmptyState, ErrorAlert, Field, PageHeader } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

const DEFAULT_DEPOT = { lat: "10.7769", lng: "106.7009" }; // kho mặc định (Quận 1, TP.HCM)

function OrderRow({ order, checked, onToggle }) {
  const totalKg = (order.items || []).reduce((sum, it) => sum + (it.weight_kg || 0) * (it.quantity || 1), 0);
  return (
    <TableRow>
      <TableCell>
        <input
          type="checkbox"
          checked={checked}
          onChange={() => onToggle(order.order_id)}
          aria-label={`Chọn đơn ${order.order_code}`}
        />
      </TableCell>
      <TableCell className="font-mono font-medium">{order.order_code}</TableCell>
      <TableCell>{order.customer_name}</TableCell>
      <TableCell className="max-w-[260px] truncate" title={order.delivery_address}>
        {order.delivery_address}
      </TableCell>
      <TableCell>{totalKg ? `${totalKg.toFixed(1)} kg` : "—"}</TableCell>
    </TableRow>
  );
}

function ResultSummary({ result }) {
  if (!result) return null;
  return (
    <div className="space-y-3">
      {result.created_routes.length > 0 && (
        <div className="border-success/30 bg-success/10 rounded-lg border p-3">
          <p className="flex items-center gap-1.5 text-sm font-medium">
            <CheckCircle2 className="text-success size-4" /> Đã tạo {result.created_routes.length} tuyến
          </p>
          <ul className="text-muted-foreground mt-1.5 space-y-0.5 text-xs">
            {result.created_routes.map((r) => (
              <li key={r.route_id}>
                Tuyến #{r.route_id} — {r.shipper_name} ({r.stops.length} điểm giao)
              </li>
            ))}
          </ul>
        </div>
      )}
      {result.failed_groups.length > 0 && (
        <div className="border-destructive/30 bg-destructive/10 rounded-lg border p-3">
          <p className="flex items-center gap-1.5 text-sm font-medium">
            <XCircle className="text-destructive size-4" /> {result.failed_groups.length} nhóm bị chặn
          </p>
          <ul className="text-muted-foreground mt-1.5 space-y-0.5 text-xs">
            {result.failed_groups.map((f, i) => (
              <li key={i}>
                Shipper #{f.shipper_id} ({f.order_codes.join(", ")}): {f.reason}
              </li>
            ))}
          </ul>
        </div>
      )}
      {result.unassigned_order_codes.length > 0 && (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3">
          <p className="text-sm font-medium">Chưa phân (hết shipper rảnh)</p>
          <p className="text-muted-foreground mt-1 text-xs">{result.unassigned_order_codes.join(", ")}</p>
        </div>
      )}
    </div>
  );
}

export default function MultiVehicleRoutingPage() {
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState(() => new Set());
  const [depotLat, setDepotLat] = useState(DEFAULT_DEPOT.lat);
  const [depotLng, setDepotLng] = useState(DEFAULT_DEPOT.lng);
  const [selectedShippers, setSelectedShippers] = useState(() => new Set());

  const {
    data: orders = [],
    isFetching: loadingOrders,
    error: ordersError,
    refetch: refetchOrders,
  } = useQuery({ queryKey: ["orders", "CONFIRMED"], queryFn: () => listOrders("CONFIRMED") });

  const { data: shippers = [] } = useQuery({
    queryKey: ["shippers-management", false],
    queryFn: () => listShippers(false),
  });
  const availableShippers = useMemo(() => shippers.filter((s) => s.status === "AVAILABLE"), [shippers]);

  const toggleOrder = (orderId) =>
    setSelected((cur) => {
      const next = new Set(cur);
      if (next.has(orderId)) next.delete(orderId);
      else next.add(orderId);
      return next;
    });

  const toggleShipper = (shipperId) =>
    setSelectedShippers((cur) => {
      const next = new Set(cur);
      if (next.has(shipperId)) next.delete(shipperId);
      else next.add(shipperId);
      return next;
    });

  const planMutation = useMutation({
    mutationFn: () =>
      planMultiVehicleRoutes({
        orderIds: Array.from(selected),
        depot: { lat: Number(depotLat), lng: Number(depotLng) },
        shipperIds: selectedShippers.size ? Array.from(selectedShippers) : null,
      }),
    onSuccess: () => {
      setSelected(new Set());
      queryClient.invalidateQueries({ queryKey: ["orders"] });
      queryClient.invalidateQueries({ queryKey: ["shippers-management"] });
    },
  });

  const error = ordersError?.message || planMutation.error?.message || "";

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="VRP đa xe"
        title="Phân tuyến nhiều đơn cho nhiều shipper"
        description="Chọn các đơn đã xác nhận, hệ thống chia theo góc quét quanh kho (sweep) và giao mỗi nhóm cho một shipper đang rảnh."
        actions={
          <Button variant="outline" onClick={() => refetchOrders()} disabled={loadingOrders}>
            <RefreshCw className={loadingOrders ? "animate-spin" : ""} /> Làm mới
          </Button>
        }
      />

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Field
          id="depot-lat"
          label="Vĩ độ kho (lat)"
          type="number"
          step="any"
          value={depotLat}
          onChange={(e) => setDepotLat(e.target.value)}
        />
        <Field
          id="depot-lng"
          label="Kinh độ kho (lng)"
          type="number"
          step="any"
          value={depotLng}
          onChange={(e) => setDepotLng(e.target.value)}
        />
      </div>

      <div className="space-y-1.5">
        <span className="text-xs font-medium">Giới hạn shipper tham gia (bỏ trống = dùng mọi shipper đang rảnh)</span>
        <div className="flex flex-wrap gap-1.5">
          {availableShippers.length === 0 && (
            <span className="text-muted-foreground text-xs">Không có shipper nào đang rảnh.</span>
          )}
          {availableShippers.map((s) => (
            <button
              key={s.shipper_id}
              type="button"
              onClick={() => toggleShipper(s.shipper_id)}
              className={`rounded-full border px-2.5 py-1 text-xs font-medium transition-colors ${
                selectedShippers.has(s.shipper_id)
                  ? "bg-primary text-primary-foreground border-primary"
                  : "bg-background text-muted-foreground hover:bg-muted"
              }`}
            >
              {s.full_name}
            </button>
          ))}
        </div>
      </div>

      <ErrorAlert title="Có lỗi xảy ra">{error}</ErrorAlert>

      {!loadingOrders && orders.length === 0 && !error && (
        <EmptyState icon={PackageSearch}>
          Không có đơn nào ở trạng thái &ldquo;Đã xác nhận&rdquo; để phân tuyến.
        </EmptyState>
      )}

      {orders.length > 0 && (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-10" />
                <TableHead>Mã đơn</TableHead>
                <TableHead>Khách hàng</TableHead>
                <TableHead>Địa chỉ giao</TableHead>
                <TableHead>Khối lượng</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {orders.map((o) => (
                <OrderRow key={o.order_id} order={o} checked={selected.has(o.order_id)} onToggle={toggleOrder} />
              ))}
            </TableBody>
          </Table>

          <div className="flex items-center gap-3">
            <Button
              disabled={selected.size === 0 || !depotLat || !depotLng || planMutation.isPending}
              onClick={() => planMutation.mutate()}
            >
              <Split className="size-4" /> Phân tuyến {selected.size > 0 ? `(${selected.size} đơn)` : ""}
            </Button>
            <Badge variant="secondary">{availableShippers.length} shipper đang rảnh</Badge>
          </div>
        </>
      )}

      <ResultSummary result={planMutation.data} />
    </div>
  );
}
