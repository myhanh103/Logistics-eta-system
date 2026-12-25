import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, PackageCheck, RefreshCw, Timer } from "lucide-react";

import { getDelayCauses, getKpi } from "./kpiApi";
import { ErrorAlert, PageHeader, StatCard } from "@/shared/common";
import { Button } from "@/shared/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/shared/ui/card";

const RANGES = [1, 7, 30];
const REASONS = {
  CUSTOMER_UNAVAILABLE: "Khách vắng nhà",
  WRONG_ADDRESS: "Sai địa chỉ",
  REFUSED: "Khách từ chối nhận",
  DAMAGED: "Hàng hư hỏng",
  OTHER: "Lý do khác",
};
const SERIES = [
  { key: "onTime", label: "Giao xong, không trễ", color: "bg-success" },
  { key: "late", label: "Giao trễ hạn", color: "bg-destructive" },
  { key: "failed", label: "Giao thất bại", color: "bg-foreground" },
];

const pct = (v) => (v == null ? "—" : `${Math.round(v * 100)}%`);
const minutes = (v) => (v == null ? "—" : `${v.toLocaleString("vi-VN", { maximumFractionDigits: 1 })} phút`);
const dayLabel = (iso) => `${iso.slice(8)}/${iso.slice(5, 7)}`;

const sample = (n, min, unit) =>
  n === 0 ? "Chưa có dữ liệu" : `${n} ${unit}${n < min ? ", còn ít nên số dễ dao động" : ""}`;

function DailyChart({ daily }) {
  const rows = daily.map((d) => ({ ...d, onTime: d.delivered - d.late, total: d.delivered + d.failed }));
  const max = Math.max(...rows.map((r) => r.total), 1);
  if (!rows.some((r) => r.total)) {
    return (
      <p className="text-muted-foreground py-8 text-center text-sm">Chưa có đơn nào giao xong trong thời gian này.</p>
    );
  }
  return (
    <div className="space-y-3">
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
        {SERIES.map((s) => (
          <li key={s.key} className="flex items-center gap-1.5">
            <span className={`size-2.5 rounded-sm ${s.color}`} /> {s.label}
          </li>
        ))}
      </ul>
      <div className="flex h-44 items-end gap-1 border-b" aria-hidden="true">
        {rows.map((r) => (
          <div
            key={r.date}
            className="hover:bg-muted flex h-full flex-1 flex-col items-center justify-end rounded-t"
            title={`${dayLabel(r.date)}: ${SERIES.map((s) => `${s.label.toLowerCase()} ${r[s.key]}`).join(", ")}`}
          >
            {rows.length <= 7 && r.total > 0 && <span className="mb-1 text-xs tabular-nums">{r.total}</span>}
            <div
              className="flex w-full max-w-6 flex-col-reverse gap-0.5 overflow-hidden rounded-t"
              style={{ height: `${(r.total / max) * 85}%` }}
            >
              {SERIES.map(
                (s) => r[s.key] > 0 && <div key={s.key} className={s.color} style={{ flexGrow: r[s.key] }} />,
              )}
            </div>
          </div>
        ))}
      </div>
      <div className="text-muted-foreground flex justify-between text-xs" aria-hidden="true">
        <span>{dayLabel(rows[0].date)}</span>
        {rows.length > 1 && <span>{dayLabel(rows.at(-1).date)}</span>}
      </div>
      <details className="text-sm">
        <summary className="cursor-pointer">Xem dạng bảng</summary>
        <table className="mt-2 w-full tabular-nums">
          <thead className="text-muted-foreground text-xs">
            <tr>
              <th className="py-1 text-left font-medium">Ngày</th>
              {SERIES.map((s) => (
                <th key={s.key} className="py-1 text-right font-medium">
                  {s.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.date} className="border-t">
                <td className="py-1">{dayLabel(r.date)}</td>
                {SERIES.map((s) => (
                  <td key={s.key} className="py-1 text-right">
                    {r[s.key]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}

function Rows({ items }) {
  return (
    <dl className="divide-y text-sm">
      {items.map(([label, value]) => (
        <div key={label} className="flex justify-between gap-4 py-2">
          <dt className="text-muted-foreground">{label}</dt>
          <dd className="text-right font-medium tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const clock = (iso) =>
  new Date(iso).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });

function DelayCauses({ days }) {
  const { data, error } = useQuery({ queryKey: ["delay-causes", days], queryFn: () => getDelayCauses(days) });
  const total = data?.causes.reduce((sum, c) => sum + c.minutes, 0) || 0;
  const labels = Object.fromEntries((data?.causes || []).map((c) => [c.cause, c.label]));
  return (
    <Card>
      <CardHeader>
        <CardTitle>Vì sao giao trễ</CardTitle>
        <CardDescription>
          Chia số phút trễ theo mốc giờ đã ghi: bắt đầu tuyến, tới nơi, xác nhận giao. Đây là ước lượng, có thể lẫn vài
          phút giữa giao lâu và đường chậm.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <ErrorAlert>{error?.message}</ErrorAlert>
        {data && data.late_orders === 0 && (
          <p className="text-muted-foreground text-sm">Không có đơn giao trễ trong thời gian này.</p>
        )}
        {data && data.late_orders > 0 && (
          <>
            <ul className="space-y-2.5 text-sm">
              {[...data.causes]
                .sort((a, b) => b.minutes - a.minutes)
                .map((c) => (
                  <li key={c.cause}>
                    <div className="flex justify-between gap-4">
                      <span>{c.label}</span>
                      <span className="font-medium tabular-nums">
                        {minutes(c.minutes)}
                        <span className="text-muted-foreground font-normal"> · chính ở {c.orders} đơn</span>
                      </span>
                    </div>
                    <div className="bg-muted mt-1 h-1.5 overflow-hidden rounded-full" aria-hidden="true">
                      <div
                        className="bg-primary h-full rounded-full"
                        style={{ width: `${total ? (c.minutes / total) * 100 : 0}%` }}
                      />
                    </div>
                  </li>
                ))}
            </ul>
            <details className="text-sm">
              <summary className="cursor-pointer">Xem từng đơn trễ ({data.late_orders})</summary>
              <ul className="mt-2 divide-y">
                {data.orders.map((o) => (
                  <li key={o.order_id} className="py-2">
                    <span className="font-mono font-medium">{o.order_code}</span> trễ {minutes(o.late_min)} ·{" "}
                    {o.shipper_name}, tuyến #{o.route_id}, giao lúc {clock(o.completed_at)}
                    <span className="text-muted-foreground block text-xs">
                      {Object.entries(o.parts)
                        .map(([cause, min]) => `${labels[cause]}: ${minutes(min)}`)
                        .join(" · ")}
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          </>
        )}
      </CardContent>
    </Card>
  );
}

export default function KpiPage() {
  const [days, setDays] = useState(7);
  const { data, error, isFetching, refetch } = useQuery({ queryKey: ["kpi", days], queryFn: () => getKpi(days) });
  const d = data?.deliveries;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Quản lý"
        title="Chỉ số vận hành"
        description="Tính từ các đơn shipper đã xác nhận giao hoặc báo thất bại."
        actions={
          <>
            {RANGES.map((n) => (
              <Button
                key={n}
                size="sm"
                variant={days === n ? "default" : "outline"}
                aria-pressed={days === n}
                onClick={() => setDays(n)}
              >
                {n === 1 ? "Hôm nay" : `${n} ngày`}
              </Button>
            ))}
            <Button size="sm" variant="outline" onClick={() => refetch()} disabled={isFetching} aria-label="Làm mới">
              <RefreshCw className={isFetching ? "animate-spin" : ""} />
            </Button>
          </>
        }
      />
      <ErrorAlert title="Không tải được chỉ số">{error?.message}</ErrorAlert>
      {!data && !error && <p className="text-muted-foreground text-sm">Đang tải…</p>}
      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Giao đúng hạn"
              value={pct(d.on_time_rate)}
              hint={sample(d.with_deadline, data.min_sample, "đơn có hạn")}
              icon={CheckCircle2}
              tone="success"
            />
            <StatCard
              label="Giao thành công"
              value={pct(d.success_rate)}
              hint={sample(d.delivered + d.failed, data.min_sample, "đơn")}
              icon={PackageCheck}
            />
            <StatCard
              label="ETA lệch trung bình"
              value={minutes(data.eta.first.mae_min)}
              hint={`Dự báo đầu tiên · ${sample(data.eta.samples, data.min_sample, "điểm giao")}`}
              icon={Timer}
            />
            <StatCard
              label="Giao thất bại"
              value={d.failed}
              hint={`${d.late} đơn giao trễ hạn`}
              icon={AlertTriangle}
              tone={d.failed ? "destructive" : "default"}
            />
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Đơn theo ngày</CardTitle>
              <CardDescription>Số đơn kết thúc mỗi ngày, theo giờ Việt Nam</CardDescription>
            </CardHeader>
            <CardContent>
              <DailyChart daily={data.daily} />
            </CardContent>
          </Card>

          <DelayCauses days={days} />

          <Card>
            <CardHeader>
              <CardTitle>Tỉ lệ sử dụng tải</CardTitle>
              <CardDescription>
                Hàng mang theo so với tải trọng xe, của các tuyến đã xuất phát ·{" "}
                {sample(data.load.routes, data.min_sample, "tuyến")}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {data.load.routes ? (
                <Rows
                  items={[
                    ["Cả đội xe", pct(data.load.rate)],
                    ...data.load.vehicles.map((v) => [`${v.plate_number} (${v.routes} tuyến)`, pct(v.rate)]),
                  ]}
                />
              ) : (
                <p className="text-muted-foreground text-sm">
                  Chưa có tuyến nào xuất phát, hoặc xe chưa khai tải trọng ở trang Phương tiện và kho.
                </p>
              )}
            </CardContent>
          </Card>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader>
                <CardTitle>Lý do thất bại</CardTitle>
              </CardHeader>
              <CardContent>
                {data.failure_reasons.length ? (
                  <Rows items={data.failure_reasons.map((r) => [REASONS[r.reason] || r.reason, r.count])} />
                ) : (
                  <p className="text-muted-foreground text-sm">Không có đơn thất bại.</p>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Chất lượng dự báo</CardTitle>
              </CardHeader>
              <CardContent>
                <Rows
                  items={[
                    ["Dự báo đầu lệch không quá 10 phút", pct(data.eta.first.within_10_min)],
                    ["Dự báo cuối lệch trung bình", minutes(data.eta.last.mae_min)],
                    ["Cảnh báo trễ đúng", pct(data.eta.alerts.precision)],
                    ["Đơn trễ được báo trước", pct(data.eta.alerts.recall)],
                    ["ETA phải ước lượng vì mất OSRM", pct(data.data_quality.fallback_rate)],
                  ]}
                />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Đề xuất chia đơn</CardTitle>
              </CardHeader>
              <CardContent>
                <Rows
                  items={[
                    ["Đã duyệt", data.dispatch.approved],
                    ["Đã bỏ", data.dispatch.rejected],
                    ["Chưa quyết định", data.dispatch.waiting],
                  ]}
                />
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
