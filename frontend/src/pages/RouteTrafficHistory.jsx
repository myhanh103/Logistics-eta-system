import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiRequest } from "../services/api";

const labels = { map_estimate: "Map Estimate", map_api_forecast: "TomTom Forecast", map_api_live: "TomTom Live" };
const slots = {
  dem: "Đêm (00–05h)",
  sang_som: "Sáng sớm (06h)",
  cao_diem_sang: "Cao điểm sáng (07–09h)",
  trua: "Trưa (10–14h)",
  cao_diem_chieu: "Cao điểm chiều (15–19h)",
  toi: "Tối (20–23h)",
};
const fmt = (v, n = 2) => Number(v).toLocaleString("vi-VN", { maximumFractionDigits: n });

export default function RouteTrafficHistory({ trafficFilter }) {
  const [route, setRoute] = useState(trafficFilter?.route || "all");
  const [slot, setSlot] = useState(trafficFilter?.slot || "all");
  const [source, setSource] = useState("all");
  useEffect(() => {
    setRoute(trafficFilter?.route || "all");
    setSlot(trafficFilter?.slot || "all");
  }, [trafficFilter?.route, trafficFilter?.slot, trafficFilter?.ts]);
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ["traffic-history-13"],
    queryFn: () => apiRequest("/traffic/route-history"),
  });
  const routes = data?.routes || [];
  const rows = (data?.rows || []).filter(
    (r) =>
      (route === "all" || r.route_id === route) &&
      (source === "all" || r.label_type === source) &&
      (slot === "all" || r.time_slot === slot),
  );
  const n = rows.reduce((s, r) => s + r.samples, 0);
  const review = rows.reduce((s, r) => s + r.review_rows, 0);
  function exportCsv() {
    const keys = [
      "route_id",
      "route_name",
      "label_type",
      "time_slot",
      "samples",
      "speed_proxy_mean_kmh",
      "speed_proxy_min_kmh",
      "speed_proxy_max_kmh",
      "eta_mean_min",
      "review_rows",
    ];
    const esc = (v) => '"' + String(v ?? "").replaceAll('"', '""') + '"';
    const body = [keys.join(","), ...rows.map((r) => keys.map((k) => esc(r[k])).join(","))].join("\n");
    const url = URL.createObjectURL(new Blob(["\uFEFF" + body], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "route-history-proxy.csv";
    a.click();
    URL.revokeObjectURL(url);
  }
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold">Giao thông theo tuyến · R1–R13</h2>
          <p className="text-sm text-muted-foreground">Tổng hợp lịch sử theo tuyến, nguồn nhãn và khung giờ.</p>
        </div>
        <div className="flex gap-2">
          <button className="rounded-md border px-3 py-2" onClick={() => refetch()} disabled={isFetching}>
            Làm mới
          </button>
          <button className="rounded-md border px-3 py-2" onClick={exportCsv} disabled={!rows.length}>
            Xuất CSV
          </button>
        </div>
      </div>
      <div className="rounded-lg border border-amber-500/50 bg-amber-500/10 p-3 text-sm">
        <b>Chỉ số tham chiếu lịch sử, không phải đo giao thông trực tiếp.</b> Tốc độ proxy = khoảng cách OSRM × 60 / ETA
        nhãn bản đồ. Không suy ra tốc độ từng đoạn đường hoặc tình trạng giao thông hiện tại. R4–R13 chỉ có Map
        Estimate; hình học tuyến chưa xác minh đầy đủ.
      </div>
      <div className="flex flex-wrap gap-3 rounded-lg border bg-card p-4">
        <label className="flex flex-col gap-1 text-sm font-medium">
          Mã tuyến
          <select
            className="rounded-md border bg-background p-2"
            value={route}
            onChange={(e) => setRoute(e.target.value)}
          >
            <option value="all">Tất cả tuyến</option>
            {routes.map((r) => (
              <option key={r.route_id} value={r.route_id}>
                {r.route_id} – {r.route_name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium">
          Nguồn nhãn
          <select
            className="rounded-md border bg-background p-2"
            value={source}
            onChange={(e) => setSource(e.target.value)}
          >
            <option value="all">Tất cả (tách từng nguồn)</option>
            {Object.entries(labels).map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium">
          Khung giờ
          <select
            className="rounded-md border bg-background p-2"
            value={slot}
            onChange={(e) => setSlot(e.target.value)}
          >
            <option value="all">Tất cả khung giờ</option>
            {Object.entries(slots).map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && (
        <p role="alert" className="text-destructive">
          Không tải được thống kê tuyến: {error.message}
        </p>
      )}
      {isFetching && <p className="text-muted-foreground">Đang tải...</p>}
      {data && (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-lg border bg-card p-4">
              <div className="text-sm text-muted-foreground">Tuyến có mẫu trong bộ lọc</div>
              <b className="text-2xl">
                {new Set(rows.map((r) => r.route_id)).size} / {routes.length}
              </b>
            </div>
            <div className="rounded-lg border bg-card p-4">
              <div className="text-sm text-muted-foreground">Mẫu nhãn lịch sử</div>
              <b className="text-2xl">{fmt(n, 0)}</b>
              <div className="text-xs text-muted-foreground">Toàn bộ: {fmt(data.total_samples, 0)}</div>
            </div>
            <div className="rounded-lg border bg-card p-4">
              <div className="text-sm text-muted-foreground">Mẫu cần đối soát</div>
              <b className="text-2xl">{fmt(review, 0)}</b>
            </div>
          </div>
          <div className="rounded-lg border bg-card p-4">
            <h3 className="mb-3 font-semibold">Tốc độ proxy theo tuyến và khung giờ</h3>
            {!rows.length ? (
              <p className="text-sm text-muted-foreground">
                Không có dữ liệu cho bộ lọc này. Không tự tạo dữ liệu cho tuyến hoặc nguồn thiếu.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-muted">
                    <tr>
                      {[
                        "Tuyến",
                        "Nguồn nhãn",
                        "Khung giờ",
                        "ETA TB (phút)",
                        "Tốc độ proxy TB (km/h)",
                        "Min–Max (km/h)",
                        "Số mẫu",
                        "Cần đối soát",
                      ].map((h) => (
                        <th className="p-2 text-left whitespace-nowrap" key={h}>
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.route_id + "_" + r.label_type + "_" + r.time_slot} className="border-b">
                        <td className="p-2 min-w-48">
                          <b>{r.route_id}</b>
                          <div className="text-xs text-muted-foreground">{r.route_name}</div>
                        </td>
                        <td className="p-2 whitespace-nowrap">{labels[r.label_type]}</td>
                        <td className="p-2 whitespace-nowrap">{slots[r.time_slot]}</td>
                        <td className="p-2 tabular-nums">{fmt(r.eta_mean_min)}</td>
                        <td className="p-2 tabular-nums">{fmt(r.speed_proxy_mean_kmh)}</td>
                        <td className="p-2 whitespace-nowrap">
                          {fmt(r.speed_proxy_min_kmh)}–{fmt(r.speed_proxy_max_kmh)}
                        </td>
                        <td className="p-2">{fmt(r.samples, 0)}</td>
                        <td className="p-2">{fmt(r.review_rows, 0)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
