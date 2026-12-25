import { useState } from "react";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, History, Loader2, RefreshCw, TriangleAlert, X } from "lucide-react";

import {
  decideReoptSuggestion,
  downloadRouteGpx,
  getEtaHistory,
  listAuditLog,
  listExceptions,
  listReoptSuggestions,
  listRoutes,
  resolveException,
} from "./dispatchApi";
import { decideDispatch, proposeRescue } from "./vrpApi";
import {
  AUDIT_ENTITIES,
  auditActionLabel,
  auditEntityLabel,
  categoryLabel,
  diffSequence,
  formatMinutes,
  formatTime,
  routeOptionLabel,
  shapeEtaHistory,
  suggestionStatusLabel,
} from "./dispatchData";
import { EmptyState, ErrorAlert, PageHeader, SuccessAlert } from "@/shared/common";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/shared/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

const AUDIT_PAGE = 50;

function QueryState({ query, empty, emptyText, children }) {
  if (query.isLoading) return <p className="text-muted-foreground text-sm">Đang tải...</p>;
  if (query.error) return <ErrorAlert title="Không tải được dữ liệu">{query.error.message}</ErrorAlert>;
  if (empty) return <EmptyState icon={History}>{emptyText}</EmptyState>;
  return children;
}

const confirmed = (message) => window.confirm(message);

function RoutePicker({ routes, value, onChange }) {
  return (
    <select
      aria-label="Chọn tuyến"
      className="border-input bg-background h-9 rounded-md border px-3 text-sm shadow-xs"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      <option value="">— Chọn tuyến —</option>
      {routes.map((r) => (
        <option key={r.route_id} value={r.route_id}>
          {routeOptionLabel(r)}
        </option>
      ))}
    </select>
  );
}

function ReoptSection({ routes }) {
  const queryClient = useQueryClient();
  const [routeId, setRouteId] = useState("");
  const key = ["dispatch-reopt", routeId];
  const query = useQuery({ queryKey: key, queryFn: () => listReoptSuggestions(routeId), enabled: !!routeId });
  const mutation = useMutation({
    mutationFn: ({ suggestionId, approve }) => decideReoptSuggestion(routeId, suggestionId, approve),
    onSettled: () => queryClient.invalidateQueries({ queryKey: key }),
  });
  const decide = (s, approve) => {
    const verb = approve ? "Duyệt và áp dụng thứ tự mới" : "Từ chối đề xuất";
    if (confirmed(`${verb} cho tuyến #${routeId}?`)) mutation.mutate({ suggestionId: s.suggestion_id, approve });
  };
  const items = query.data || [];

  return (
    <div className="space-y-4">
      <RoutePicker routes={routes} value={routeId} onChange={setRouteId} />
      <ErrorAlert title="Thao tác thất bại">{mutation.error?.message}</ErrorAlert>
      {!routeId ? (
        <EmptyState icon={History}>Chọn một tuyến để xem đề xuất tính lại.</EmptyState>
      ) : (
        <QueryState query={query} empty={items.length === 0} emptyText="Tuyến này chưa có đề xuất tính lại.">
          <div className="grid gap-4 lg:grid-cols-2">
            {items.map((s) => (
              <Card key={s.suggestion_id} className="bg-ai-surface shadow-xs">
                <CardHeader>
                  <CardTitle className="flex items-center gap-2 text-base">
                    Đề xuất #{s.suggestion_id}
                    <Badge variant={s.status === "PENDING" ? "default" : "secondary"}>
                      {suggestionStatusLabel(s.status)}
                    </Badge>
                  </CardTitle>
                  <CardDescription>
                    {s.reason} · Tiết kiệm {formatMinutes(s.improvement_s == null ? null : s.improvement_s / 60)} ·{" "}
                    {formatTime(s.created_at)}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Mã đơn</TableHead>
                        <TableHead>Thứ tự cũ</TableHead>
                        <TableHead>Thứ tự mới</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {diffSequence(s.current_sequence, s.proposed_sequence).map((r) => (
                        <TableRow key={r.orderCode} className={r.moved ? "font-medium" : ""}>
                          <TableCell>{r.orderCode}</TableCell>
                          <TableCell>{r.from ?? "—"}</TableCell>
                          <TableCell>{r.to}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                  {s.status === "PENDING" && (
                    <div className="flex gap-2">
                      <Button size="sm" disabled={mutation.isPending} onClick={() => decide(s, true)}>
                        <Check className="size-4" /> Duyệt
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={mutation.isPending}
                        onClick={() => decide(s, false)}
                      >
                        <X className="size-4" /> Từ chối
                      </Button>
                    </div>
                  )}
                </CardContent>
              </Card>
            ))}
          </div>
        </QueryState>
      )}
    </div>
  );
}

const minute = (n) => `${n.toLocaleString("vi-VN")} phút`;

function RescuePlan({ plan, onDecide, busy }) {
  const { chosen } = plan;
  return (
    <Card className="bg-ai-surface">
      <CardHeader>
        <CardTitle className="text-base">
          Tuyến #{plan.route_id} hỏng xe: {chosen.shipper_name} nhận {plan.summary.orders} đơn
        </CardTitle>
        <CardDescription>
          Chưa chuyển đơn nào. {chosen.mode === "idle" ? "Xuất phát từ kho" : `Đang chạy tuyến #${chosen.route_id}`}, xe{" "}
          {chosen.plate_number}, tới chỗ xe hỏng khoảng {formatTime(chosen.pickup_eta)}.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <ul className="list-disc space-y-1 pl-5">
          {plan.reasons.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
        <ol className="flex flex-wrap gap-1.5 text-xs">
          {chosen.stops.map((s, i) => (
            <li key={s.order_id} className="rounded-md border px-2 py-1">
              {i + 1}. <span className="font-mono">{s.order_code}</span> {formatTime(s.eta)}
              {s.rescued && " · nhận thêm"}
            </li>
          ))}
        </ol>
        {plan.others.length > 0 && (
          <details>
            <summary className="text-muted-foreground cursor-pointer text-xs">Người khác đã xét</summary>
            <ul className="mt-1 space-y-0.5 text-xs">
              {plan.others.map((o) => (
                <li key={`${o.mode}-${o.shipper_id}`}>
                  {o.shipper_name}:{" "}
                  {o.blocked || `thêm ${minute(o.added_travel_min)} chạy, ${minute(o.added_late_min)} trễ`}
                </li>
              ))}
            </ul>
          </details>
        )}
        <p className="text-muted-foreground text-xs">
          Độ tin cậy: {plan.confidence === "low" ? "thấp" : "trung bình"}. {plan.confidence_note}.
        </p>
        <div className="flex gap-2">
          <Button size="sm" disabled={busy} onClick={() => onDecide(true)}>
            <Check className="size-4" /> Duyệt, chuyển đơn
          </Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => onDecide(false)}>
            <X className="size-4" /> Bỏ
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function ExceptionsSection() {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["dispatch-exceptions"], queryFn: () => listExceptions("OPEN") });
  const mutation = useMutation({
    mutationFn: (id) => resolveException(id),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["dispatch-exceptions"] }),
  });
  const rescue = useMutation({ mutationFn: proposeRescue, onMutate: () => decide.reset() });
  const decide = useMutation({
    mutationFn: (approve) => decideDispatch(rescue.data.decision_id, approve),
    onSuccess: () => rescue.reset(),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["dispatch-routes"] }),
  });
  const done = decide.data?.created_routes;
  const failed = decide.data?.failed_groups?.[0];
  const resolve = (e) => {
    if (confirmed(`Đánh dấu sự cố #${e.exception_id} (${categoryLabel(e.category)}) là đã xử lý?`)) {
      mutation.mutate(e.exception_id);
    }
  };
  const items = query.data || [];

  return (
    <div className="space-y-4">
      <ErrorAlert title="Thao tác thất bại">
        {mutation.error?.message || rescue.error?.message || decide.error?.message || failed?.reason}
      </ErrorAlert>
      {done?.length > 0 && (
        <SuccessAlert>
          Đã chuyển đơn sang tuyến #{done[0].route_id} của {done[0].shipper_name}.
        </SuccessAlert>
      )}
      {rescue.data && <RescuePlan plan={rescue.data} busy={decide.isPending} onDecide={(ok) => decide.mutate(ok)} />}
      <QueryState query={query} empty={items.length === 0} emptyText="Không có sự cố nào đang mở.">
        <Table stack>
          <TableHeader>
            <TableRow>
              <TableHead>Sự cố</TableHead>
              <TableHead>Tuyến</TableHead>
              <TableHead>Loại</TableHead>
              <TableHead>Ghi chú</TableHead>
              <TableHead>Báo lúc</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((e) => (
              <TableRow key={e.exception_id}>
                <TableCell>#{e.exception_id}</TableCell>
                <TableCell data-label="Tuyến">#{e.route_id}</TableCell>
                <TableCell data-label="Loại">{categoryLabel(e.category)}</TableCell>
                <TableCell data-label="Ghi chú">{e.note || "—"}</TableCell>
                <TableCell data-label="Báo lúc">{formatTime(e.created_at)}</TableCell>
                <TableCell className="space-x-2">
                  {e.category === "VEHICLE_BREAKDOWN" && (
                    <Button size="sm" disabled={rescue.isPending} onClick={() => rescue.mutate(e.route_id)}>
                      {rescue.isPending && rescue.variables === e.route_id && <Loader2 className="animate-spin" />}
                      Tìm người nhận đơn
                    </Button>
                  )}
                  <Button size="sm" variant="outline" disabled={mutation.isPending} onClick={() => resolve(e)}>
                    {mutation.isPending && mutation.variables === e.exception_id ? (
                      <Loader2 className="animate-spin" />
                    ) : (
                      <Check className="size-4" />
                    )}
                    Đã xử lý
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </QueryState>
    </div>
  );
}

function AuditSection() {
  const [filter, setFilter] = useState({ entity_type: "", actor: "" });
  const query = useInfiniteQuery({
    queryKey: ["dispatch-audit", filter],
    queryFn: ({ pageParam }) => listAuditLog({ ...filter, before_id: pageParam, limit: AUDIT_PAGE }),
    initialPageParam: undefined,
    getNextPageParam: (page) => (page.length < AUDIT_PAGE ? undefined : page.at(-1).audit_id),
  });
  const items = query.data?.pages.flat() || [];
  const search = (e) => {
    e.preventDefault();
    setFilter({ ...filter, actor: new FormData(e.currentTarget).get("actor").trim() });
  };
  return (
    <div className="space-y-4">
      <form className="flex flex-wrap items-end gap-3" onSubmit={search}>
        <select
          aria-label="Lọc đối tượng"
          className="border-input bg-background h-9 rounded-md border px-3 text-sm shadow-xs"
          value={filter.entity_type}
          onChange={(e) => setFilter({ ...filter, entity_type: e.target.value })}
        >
          <option value="">Mọi đối tượng</option>
          {Object.entries(AUDIT_ENTITIES).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <Input name="actor" aria-label="Tìm người làm" placeholder="Tên người làm" className="w-48" />
        <Button type="submit" variant="outline">
          Lọc
        </Button>
      </form>
      <QueryState query={query} empty={items.length === 0} emptyText="Không có dòng nhật ký nào khớp.">
        <Table stack>
          <TableHeader>
            <TableRow>
              <TableHead>Thời điểm</TableHead>
              <TableHead>Người thực hiện</TableHead>
              <TableHead>Hành động</TableHead>
              <TableHead>Đối tượng</TableHead>
              <TableHead>Chi tiết</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((a) => (
              <TableRow key={a.audit_id}>
                <TableCell>{formatTime(a.created_at)}</TableCell>
                <TableCell data-label="Người thực hiện" title={a.actor_username}>
                  {a.actor_user_id == null ? "Hệ thống" : a.actor_name}
                </TableCell>
                <TableCell data-label="Hành động">{auditActionLabel(a.action)}</TableCell>
                <TableCell data-label="Đối tượng">{auditEntityLabel(a.entity_type, a.entity_id)}</TableCell>
                <TableCell data-label="Chi tiết" className="break-words whitespace-normal">
                  {a.detail || "—"}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {query.hasNextPage && (
          <Button
            variant="outline"
            className="mt-3"
            disabled={query.isFetchingNextPage}
            onClick={() => query.fetchNextPage()}
          >
            Xem thêm
          </Button>
        )}
      </QueryState>
    </div>
  );
}

function EtaHistorySection({ routes }) {
  const [routeId, setRouteId] = useState("");
  const query = useQuery({
    queryKey: ["dispatch-eta-history", routeId],
    queryFn: async () => shapeEtaHistory(await getEtaHistory(routeId)),
    enabled: !!routeId,
  });
  const rows = query.data || [];
  const gpx = useMutation({ mutationFn: () => downloadRouteGpx(routeId) });
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <RoutePicker routes={routes} value={routeId} onChange={setRouteId} />
        <Button variant="outline" disabled={!routeId || gpx.isPending} onClick={() => gpx.mutate()}>
          Tải vết GPS (GPX)
        </Button>
      </div>
      <ErrorAlert title="Không tải được vết GPS">{gpx.error?.message}</ErrorAlert>
      {!routeId ? (
        <EmptyState icon={History}>Chọn một tuyến để xem lịch sử ETA.</EmptyState>
      ) : (
        <QueryState query={query} empty={rows.length === 0} emptyText="Tuyến này chưa có bản ghi ETA nào.">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Thời điểm</TableHead>
                <TableHead>Mã đơn</TableHead>
                <TableHead>ETA</TableHead>
                <TableHead>Còn lại</TableHead>
                <TableHead>Rủi ro</TableHead>
                <TableHead>Nguồn</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.id}>
                  <TableCell>{r.time}</TableCell>
                  <TableCell>{r.orderCode}</TableCell>
                  <TableCell>{r.eta}</TableCell>
                  <TableCell>{r.distance}</TableCell>
                  <TableCell>{r.risk}</TableCell>
                  <TableCell>{r.source}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </QueryState>
      )}
    </div>
  );
}

export default function DispatchPage() {
  const queryClient = useQueryClient();
  const routesQuery = useQuery({ queryKey: ["dispatch-routes"], queryFn: listRoutes });
  const routes = routesQuery.data || [];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Điều phối"
        title="Điều phối vận hành"
        description="Duyệt đề xuất tính lại tuyến, xử lý sự cố, xem nhật ký hành động và lịch sử ETA của tuyến."
        actions={
          <Button
            variant="outline"
            onClick={() =>
              queryClient.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).startsWith("dispatch-") })
            }
          >
            <RefreshCw /> Làm mới
          </Button>
        }
      />
      <ErrorAlert title="Không tải được danh sách tuyến">{routesQuery.error?.message}</ErrorAlert>
      <Tabs defaultValue="reopt">
        <TabsList>
          <TabsTrigger value="reopt">Đề xuất tính lại</TabsTrigger>
          <TabsTrigger value="exceptions">
            <TriangleAlert /> Sự cố
          </TabsTrigger>
          <TabsTrigger value="audit">Nhật ký</TabsTrigger>
          <TabsTrigger value="eta">Lịch sử ETA</TabsTrigger>
        </TabsList>
        <TabsContent value="reopt">
          <ReoptSection routes={routes} />
        </TabsContent>
        <TabsContent value="exceptions">
          <ExceptionsSection />
        </TabsContent>
        <TabsContent value="audit">
          <AuditSection />
        </TabsContent>
        <TabsContent value="eta">
          <EtaHistorySection routes={routes} />
        </TabsContent>
      </Tabs>
    </div>
  );
}
