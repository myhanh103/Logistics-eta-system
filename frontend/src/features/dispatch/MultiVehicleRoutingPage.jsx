import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, PackageSearch, RefreshCw, Split, XCircle } from "lucide-react";

import { dispatchOrder, listOrders } from "./ordersApi";
import { listDepots } from "@/features/fleet/settingsApi";
import { listShippers } from "@/features/accounts/shipperManagementApi";
import { decideDispatch, listDispatchDecisions, proposeDispatch } from "./vrpApi";
import { EmptyState, ErrorAlert, PageHeader } from "@/shared/common";
import LocationField from "@/features/places/LocationField";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/shared/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

const DEFAULT_DEPOT = { lat: 10.7769, lng: 106.7009, name: "Phường Sài Gòn" };

const dayClock = (iso) =>
  new Date(iso).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
const windowText = (order) =>
  [order.ready_at && `từ ${dayClock(order.ready_at)}`, order.deadline && `trước ${dayClock(order.deadline)}`]
    .filter(Boolean)
    .join(", ") || "—";

function OrderRow({ order, checked, onToggle }) {
  const badAddress = order.address_status === "mismatch";
  const totalKg = (order.items || []).reduce((sum, it) => sum + (it.weight_kg || 0) * (it.quantity || 1), 0);
  return (
    <TableRow data-state={checked ? "selected" : undefined}>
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
        {badAddress && (
          <span className="text-destructive block truncate text-xs" title={order.address_note}>
            Không khớp vị trí bản đồ: {order.address_note}
          </span>
        )}
      </TableCell>
      <TableCell>{totalKg ? `${totalKg.toFixed(1)} kg` : "—"}</TableCell>
      <TableCell className="whitespace-nowrap">{windowText(order)}</TableCell>
    </TableRow>
  );
}

const clock = (iso) =>
  new Date(iso).toLocaleTimeString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
  });

function Unassigned({ items }) {
  return (
    <ul className="text-muted-foreground mt-1 space-y-0.5 text-xs">
      {items.map((u) => (
        <li key={u.order_code}>
          <span className="font-mono">{u.order_code}</span>: {u.reason}
        </li>
      ))}
    </ul>
  );
}

const vnd = (n) => `${n.toLocaleString("vi-VN")} đ`;

const SUMMARY_ROWS = [
  ["late_orders", "Đơn dự kiến trễ"],
  ["unassigned", "Đơn chưa phân được"],
  ["travel_min", "Tổng phút chạy xe"],
  ["longest_route_min", "Tuyến dài nhất (phút)"],
  ["cost_vnd", "Chi phí ước tính"],
];

const shown = (key, value) => (key !== "cost_vnd" ? value : value == null ? "chưa có đơn giá" : vnd(value));

function Proposal({ proposal, onDecide, busy }) {
  const { summary, rejected_option: other } = proposal;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Đề xuất chia đơn #{proposal.decision_id}</CardTitle>
        <CardDescription>Chưa tạo tuyến nào. Xem lý do rồi duyệt hoặc bỏ.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="grid gap-4 md:grid-cols-2">
          <div className="bg-ai-surface rounded-xl p-4">
            <p className="text-sm font-medium">Vì sao chọn phương án này</p>
            <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm">
              {proposal.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
            <p className="text-muted-foreground mt-2 text-xs">
              Độ tin cậy: {proposal.confidence === "low" ? "thấp" : "trung bình"}. {proposal.confidence_note}.
            </p>
          </div>
          <table className="h-fit w-full text-sm">
            <thead className="text-muted-foreground text-xs">
              <tr>
                <th className="py-1 text-left font-medium">So sánh</th>
                <th className="py-1 text-right font-medium">Đề xuất</th>
                <th className="py-1 text-right font-medium">Bị loại: {other.method.toLowerCase()}</th>
              </tr>
            </thead>
            <tbody>
              {SUMMARY_ROWS.map(([key, label]) => (
                <tr key={key} className="border-t">
                  <td className="py-1">{label}</td>
                  <td className="py-1 text-right font-semibold tabular-nums">{shown(key, summary[key])}</td>
                  <td className="text-muted-foreground py-1 text-right tabular-nums">
                    {shown(key, other.summary[key])}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {proposal.warnings.map((w) => (
          <p key={w} className="text-warning text-sm">
            {w}
          </p>
        ))}
        {proposal.unassigned.length > 0 && (
          <div>
            <p className="text-sm font-medium">Chưa phân được {proposal.unassigned.length} đơn</p>
            <Unassigned items={proposal.unassigned} />
          </div>
        )}

        <div className="divide-y border-y">
          {proposal.routes.map((r) => (
            <div key={`${r.shipper_id}-${r.trip_no}`} className="space-y-1.5 py-3">
              <p className="flex flex-wrap items-baseline gap-x-2 text-sm">
                <strong>{r.shipper_name}</strong>
                {r.trip_no > 1 && <Badge variant="outline">Lượt {r.trip_no}</Badge>}
                <span className="text-muted-foreground">
                  {r.start_at && `rời kho ${clock(r.start_at)} · `}
                  {r.depot_name && `từ ${r.depot_name} · `}
                  {r.stops.length} điểm · khoảng {Math.round(r.duration_min)} phút
                  {r.cost_vnd != null && ` · ${vnd(r.cost_vnd)}`} · điểm phù hợp {r.score}/100
                </span>
              </p>
              <p className="text-muted-foreground text-xs">{r.reasons.join(" · ")}</p>
              <ol className="flex flex-wrap gap-1.5 text-xs">
                {r.stops.map((s, i) => (
                  <li key={s.order_id} className={`rounded-md border px-2 py-1 ${s.late ? "text-destructive" : ""}`}>
                    {i + 1}. <span className="font-mono">{s.order_code}</span> {clock(s.eta)}
                    {s.wait_min >= 1 && ` · chờ ${Math.round(s.wait_min)} phút`}
                    {s.late && " · trễ hạn"}
                  </li>
                ))}
              </ol>
              {r.alternatives.length > 0 && (
                <details className="text-xs">
                  <summary className="text-muted-foreground cursor-pointer">Shipper khác đã xét</summary>
                  <ul className="mt-1 space-y-0.5">
                    {r.alternatives.map((a) => (
                      <li key={a.shipper_id}>
                        {a.shipper_name} ({a.score}/100): {a.not_chosen_because}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          ))}
        </div>

        <div className="flex flex-wrap gap-2">
          <Button disabled={busy || proposal.routes.length === 0} onClick={() => onDecide(true)}>
            <CheckCircle2 className="size-4" /> Duyệt và tạo {proposal.routes.length} tuyến
          </Button>
          <Button variant="outline" disabled={busy} onClick={() => onDecide(false)}>
            Bỏ đề xuất
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

const DECISION_STATUS = { PROPOSED: "Chờ duyệt", APPROVED: "Đã duyệt", REJECTED: "Đã bỏ" };

function DecisionHistory({ decisions, onOpen }) {
  if (!decisions.length) return null;
  return (
    <div className="space-y-2">
      <h2 className="text-sm font-semibold">Dự kiến so với thực tế</h2>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Đề xuất</TableHead>
            <TableHead>Trạng thái</TableHead>
            <TableHead>Dự kiến trễ</TableHead>
            <TableHead>Thực tế</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {decisions.map((d) => (
            <TableRow key={d.decision_id}>
              <TableCell>#{d.decision_id}</TableCell>
              <TableCell>
                {d.kind === "AUTO" ? "Hệ thống tự gán" : DECISION_STATUS[d.status]}
                {d.decided_by_name && <span className="text-muted-foreground"> · {d.decided_by_name}</span>}
                {d.proposal && (
                  <Button
                    size="sm"
                    variant="outline"
                    className="ml-2"
                    onClick={() => onOpen({ decision_id: d.decision_id, ...d.proposal })}
                  >
                    Xem lại đề xuất #{d.decision_id}
                  </Button>
                )}
              </TableCell>
              <TableCell>{d.expected.late_orders} đơn</TableCell>
              <TableCell>
                {d.actual
                  ? `${d.actual.delivered}/${d.actual.stops} đã giao, ${d.actual.late_orders} trễ, ${d.actual.failed} thất bại`
                  : "—"}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function ResultSummary({ result }) {
  if (!result?.created_routes) return null;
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
                Tuyến #{r.route_id} — {r.shipper_name}
                {r.trip_no > 1 && `, lượt ${r.trip_no}`} ({r.stops.length} điểm giao)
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
        <div className="rounded-lg border border-warning/30 bg-warning/10 p-3">
          <p className="text-sm font-medium">Chưa phân được</p>
          <Unassigned items={result.unassigned} />
        </div>
      )}
    </div>
  );
}

export default function MultiVehicleRoutingPage() {
  const queryClient = useQueryClient();
  const [picked, setSelected] = useState(() => new Set());
  const [reopened, setReopened] = useState(null);
  const [depotPlace, setDepotPlace] = useState(DEFAULT_DEPOT);
  const { data: depots = [] } = useQuery({ queryKey: ["depots"], queryFn: listDepots });
  const [depotChoice, setDepotChoice] = useState("");
  const source = depotChoice || (depots.length ? "auto" : "manual");
  const [selectedShippers, setSelectedShippers] = useState(() => new Set());

  const {
    data: confirmed = [],
    isFetching: loadingOrders,
    error: ordersError,
    refetch: refetchOrders,
  } = useQuery({ queryKey: ["orders", "CONFIRMED"], queryFn: () => listOrders("CONFIRMED"), refetchInterval: 10_000 });
  const orders = confirmed.filter((o) => !o.waiting_for_pickup);
  const waiting = confirmed.filter((o) => o.waiting_for_pickup);
  const selected = new Set(orders.map((o) => o.order_id).filter((id) => picked.has(id)));
  const findShipper = useMutation({
    mutationFn: dispatchOrder,
    onSettled: () =>
      ["orders", "notifications", "dispatch-decisions"].forEach((key) =>
        queryClient.invalidateQueries({ queryKey: [key] }),
      ),
  });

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

  const { data: decisions = [] } = useQuery({ queryKey: ["dispatch-decisions"], queryFn: listDispatchDecisions });

  const proposeMutation = useMutation({
    mutationFn: () =>
      proposeDispatch({
        orderIds: Array.from(selected),
        depot: source === "manual" ? { lat: depotPlace.lat, lng: depotPlace.lng } : null,
        depotId: Number(source) || null,
        shipperIds: selectedShippers.size ? Array.from(selectedShippers) : null,
      }),
    onMutate: () => {
      decideMutation.reset();
      setReopened(null);
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["dispatch-decisions"] }),
  });
  const proposal = reopened || proposeMutation.data;

  const decideMutation = useMutation({
    mutationFn: (approve) => decideDispatch(proposal.decision_id, approve),
    onSuccess: (result) => {
      if (result.created_routes?.length) setSelected(new Set());
      proposeMutation.reset();
      setReopened(null);
    },
    onSettled: () =>
      ["orders", "shippers-management", "dispatch-decisions"].forEach((key) =>
        queryClient.invalidateQueries({ queryKey: [key] }),
      ),
  });
  const busy = proposeMutation.isPending || decideMutation.isPending;

  const error =
    ordersError?.message ||
    proposeMutation.error?.message ||
    decideMutation.error?.message ||
    findShipper.error?.message ||
    "";

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="VRP đa xe"
        title="Phân tuyến nhiều đơn cho nhiều shipper"
        description="Chọn các đơn đã xác nhận, hệ thống đề xuất ai giao đơn nào theo tải trọng xe, hạn giao và khu vực cấm. Bạn duyệt thì tuyến mới được tạo."
        actions={
          <Button variant="outline" onClick={() => refetchOrders()} disabled={loadingOrders}>
            <RefreshCw className={loadingOrders ? "animate-spin" : ""} /> Làm mới
          </Button>
        }
      />

      <div className="bg-secondary grid items-end gap-3 rounded-xl p-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="grid gap-1.5">
          <label className="text-xs font-medium" htmlFor="depot-source">
            Lấy hàng ở
          </label>
          <select
            id="depot-source"
            className="border-input bg-background h-9 rounded-md border px-3 text-sm shadow-xs"
            value={source}
            onChange={(e) => setDepotChoice(e.target.value)}
          >
            {depots.length > 0 && <option value="auto">Kho gần mỗi đơn nhất</option>}
            {depots.map((d) => (
              <option key={d.depot_id} value={d.depot_id}>
                {d.name}
              </option>
            ))}
            <option value="manual">Nơi khác, chọn trên bản đồ</option>
          </select>
        </div>
        {source === "manual" && (
          <div className="sm:col-span-2">
            <LocationField id="depot-place" label="Vị trí kho" value={depotPlace} onChange={setDepotPlace} />
          </div>
        )}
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
              {s.accepting === 0 ? `${s.full_name} (đang nghỉ)` : s.full_name}
            </button>
          ))}
        </div>
      </div>

      <ErrorAlert title="Có lỗi xảy ra">{error}</ErrorAlert>

      {waiting.length > 0 && (
        <section className="space-y-2 rounded-xl border p-4">
          <h2 className="text-sm font-semibold">Đơn đang chờ shipper ({waiting.length})</h2>
          <p className="text-muted-foreground text-xs">
            Hệ thống tự gán khi có người rảnh. Lý do chưa gán được nằm ở chuông thông báo.
          </p>
          {waiting.map((o) => (
            <div key={o.order_id} className="flex flex-wrap items-center gap-3 border-t pt-2 text-sm">
              <strong>{o.order_code}</strong>
              <span className="min-w-0 flex-1">
                {o.pickup_address} → {o.delivery_address}
              </span>
              <Button
                size="sm"
                variant="outline"
                disabled={findShipper.isPending}
                onClick={() => findShipper.mutate(o.order_id)}
              >
                Tìm lại ngay
              </Button>
            </div>
          ))}
        </section>
      )}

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
                <TableHead>Khung giờ nhận</TableHead>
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
              disabled={selected.size === 0 || (source === "manual" && !depotPlace) || busy}
              onClick={() => proposeMutation.mutate()}
            >
              <Split className="size-4" />{" "}
              {proposeMutation.isPending
                ? "Đang tính…"
                : `Đề xuất chia đơn ${selected.size ? `(${selected.size} đơn)` : ""}`}
            </Button>
            <Badge variant="secondary">
              {availableShippers.filter((s) => s.accepting !== 0).length} shipper đang rảnh
            </Badge>
          </div>
        </>
      )}

      {proposal && <Proposal proposal={proposal} busy={busy} onDecide={(approve) => decideMutation.mutate(approve)} />}
      <ResultSummary result={decideMutation.data} />
      <DecisionHistory
        decisions={decisions}
        onOpen={(saved) => {
          decideMutation.reset();
          setReopened(saved);
          window.scrollTo?.({ top: 0 });
        }}
      />
    </div>
  );
}
