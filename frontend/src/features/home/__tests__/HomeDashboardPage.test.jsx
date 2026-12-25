import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import HomeDashboardPage from "../HomeDashboardPage";
import { listTrips } from "@/features/tracking/trackingApi";
import { getTrafficSummary } from "@/features/traffic/trafficApi";
import { getModelMetrics } from "@/features/analytics/modelApi";

vi.mock("@/features/tracking/trackingApi", () => ({ listTrips: vi.fn() }));
vi.mock("@/features/traffic/trafficApi", () => ({ getTrafficSummary: vi.fn() }));
vi.mock("@/features/analytics/modelApi", () => ({ getModelMetrics: vi.fn() }));
vi.mock("@/features/fleet/fleetApi", () => ({ getFleetMonitor: vi.fn().mockResolvedValue([]) }));
vi.mock("@/shared/map/OpenGisMap", () => ({ default: () => null }));

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <HomeDashboardPage user={{ role: "customer" }} onNavigate={() => {}} onOpenTrip={() => {}} />
    </QueryClientProvider>,
  );
}

const row = (route_id, time_slot, avg_speed_kmh) => ({ route_id, time_slot, avg_speed_kmh, segment_id: "S" });

describe("HomeDashboardPage số liệu trung thực", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listTrips.mockResolvedValue([]);
    getModelMetrics.mockResolvedValue(null);
  });

  it("không còn bộ lọc Hôm nay/7 ngày/30 ngày", () => {
    getTrafficSummary.mockResolvedValue({ data: [] });
    renderPage();
    expect(screen.queryByText("7 ngày")).not.toBeInTheDocument();
    expect(screen.queryByText("30 ngày")).not.toBeInTheDocument();
  });

  it("API lỗi: hiện 'Chưa có dữ liệu', không có số dự phòng cứng", async () => {
    getTrafficSummary.mockRejectedValue(new Error("down"));
    renderPage();
    await waitFor(() => expect(getTrafficSummary).toHaveBeenCalled());
    expect(screen.getAllByText("Chưa có dữ liệu").length).toBeGreaterThanOrEqual(2);
    for (const fake of ["24.5", "21.2", "27.8", "24,5", "18 đoạn"]) {
      expect(screen.queryByText(new RegExp(fake))).not.toBeInTheDocument();
    }
  });

  it("listTrips lỗi: số chuyến/tỷ lệ hoàn thành hiện '—', không phải 0", async () => {
    listTrips.mockRejectedValue(new Error("down"));
    getTrafficSummary.mockResolvedValue({ data: [] });
    renderPage();
    await waitFor(() => expect(listTrips).toHaveBeenCalled());
    expect(screen.queryByText("0%")).not.toBeInTheDocument();
    expect(screen.queryByText(/0 đang chạy/)).not.toBeInTheDocument();
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(2);
  });

  it("thẻ MAE ghi chú đo độ khớp với ước tính bản đồ", () => {
    getTrafficSummary.mockResolvedValue({ data: [] });
    renderPage();
    expect(screen.getByText(/ước tính của nhà cung cấp bản đồ/)).toBeInTheDocument();
  });

  it("có dữ liệu: dùng đúng số API, không nhân hệ số, gắn nhãn mô phỏng", async () => {
    getTrafficSummary.mockResolvedValue({
      is_simulated: true,
      data: [row("R1", "trua", 20), row("R1", "toi", 30), row("R2", "trua", 10)],
    });
    renderPage();
    expect(await screen.findByText("20.0")).toBeInTheDocument();
    expect(screen.getByText(/1 đoạn đường · dữ liệu mô phỏng/)).toBeInTheDocument();
    expect(screen.getByText("25 km/h →")).toBeInTheDocument();
    expect(screen.getByText("10 km/h →")).toBeInTheDocument();
    expect(screen.getByText(/Chưa có dữ liệu/)).toBeInTheDocument();
  });

  it("API lỗi: ghi console.warn kèm ngữ cảnh thay vì nuốt im lặng", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    listTrips.mockRejectedValue(new Error("down1"));
    getTrafficSummary.mockRejectedValue(new Error("down2"));
    getModelMetrics.mockRejectedValue(new Error("down3"));
    renderPage();
    await waitFor(() => expect(warn).toHaveBeenCalledTimes(2));
    const msgs = warn.mock.calls.map((c) => String(c[0]));
    expect(screen.getByRole("alert")).toHaveTextContent("Chưa tải được danh sách chuyến");
    expect(msgs.some((m) => m.includes("giao thông"))).toBe(true);
    expect(msgs.some((m) => m.includes("mô hình"))).toBe(true);
    warn.mockRestore();
  });

  it("chuyến mô phỏng không vào số liệu, chuyến hủy có nhãn tiếng Việt", async () => {
    const trip = (trip_id, status, extra) => ({ trip_id, status, stops_completed: 0, stops_total: 2, ...extra });
    listTrips.mockResolvedValue([
      trip("TRIP_101", "IN_TRANSIT", { is_simulation: true }),
      trip("RT-1", "COMPLETED"),
      trip("RT-2", "CANCELLED"),
    ]);
    getTrafficSummary.mockResolvedValue({ data: [] });
    renderPage();
    expect(await screen.findByText("RT-2")).toBeInTheDocument();
    expect(screen.queryByText("TRIP_101")).not.toBeInTheDocument();
    expect(screen.queryByText("CANCELLED")).not.toBeInTheDocument();
    expect(screen.getAllByText("Đã hủy").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("100%")).toBeInTheDocument();
  });

  it("tải chuyến lỗi thì thử lại được", async () => {
    listTrips.mockRejectedValueOnce(new Error("mất mạng")).mockResolvedValue([]);
    getTrafficSummary.mockResolvedValue({ data: [] });
    renderPage();
    (await screen.findByRole("button", { name: "Thử lại" })).click();
    expect(await screen.findByText("Chưa có chuyến nào trong hệ thống.")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
