import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { configureStore } from "@reduxjs/toolkit";
import { Provider } from "react-redux";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import LiveTrackingPage from "../LiveTrackingPage";
import { getTripStatus, listSimulationRoutes, listTrips, simulateTripRun } from "../trackingApi";

vi.mock("../trackingApi", () => ({
  getTripStatus: vi.fn(),
  listTrips: vi.fn(),
  listSimulationRoutes: vi.fn(),
  simulateTripRun: vi.fn(),
  openTripStatusSocket: () => ({ close: () => {} }),
}));
vi.mock("@/features/fleet/fleetApi", () => ({ getFleetMonitor: vi.fn().mockResolvedValue([]) }));
vi.mock("../LiveVehicleMap", () => ({ default: () => null }));
vi.mock("@/features/places/LocationField", () => ({ default: () => null }));

const statusOf = (trip_id, extra = {}) => ({
  trip_id,
  vehicle_id: "XE-1",
  status: "IN_TRANSIT",
  completed_stops: [],
  remaining_stops: [`${trip_id}-A`],
  current_next_stop: `${trip_id}-A`,
  updated_eta_min: 12.3,
  remaining_distance_km: 4,
  delay_risk: "on_time",
  stops: [{ order_id: `${trip_id}-A`, status: "PENDING" }],
  ...extra,
});
const RUN = {
  start_at: "2026-12-23T01:00:00Z",
  source: "ML_ROUTE_ETA",
  stops: [{ order_id: "RT-7-A", planned_at: "2026-12-23T01:09:00Z", simulated_at: "2026-12-23T01:09:00Z" }],
  frames: [
    {
      lat: 10.77,
      lng: 106.7,
      at: "2026-12-23T01:00:00Z",
      progress: 0,
      completed_stops: [],
      next_stop: "RT-7-A",
      eta_next_min: 9,
      next_km: 3,
      remaining_km: 3,
      delay_risk: "on_time",
    },
  ],
};

function page(props, role = "manager") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const store = configureStore({ reducer: { auth: () => ({ user: { role } }) } });
  return (
    <Provider store={store}>
      <QueryClientProvider client={client}>
        <LiveTrackingPage {...props} />
      </QueryClientProvider>
    </Provider>
  );
}

describe("LiveTrackingPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getTripStatus.mockImplementation(async (id) => statusOf(id));
    listTrips.mockResolvedValue([
      { trip_id: "TRIP_101", status: "IN_TRANSIT", is_simulation: true, stops_completed: 0, stops_total: 1 },
      { trip_id: "RT-7", status: "IN_TRANSIT", stops_completed: 0, stops_total: 1 },
    ]);
    listSimulationRoutes.mockResolvedValue([
      {
        route_id: 7,
        trip_id: "RT-7",
        status: "COMPLETED",
        shipper_name: "Minh",
        stops: 1,
        started_at: "2026-12-20T02:00:00Z",
      },
    ]);
    simulateTripRun.mockResolvedValue(RUN);
  });

  it("TRIP_101 chọn được tuyến trong hệ thống để mô phỏng và không còn nút ghi dữ liệu thật", async () => {
    render(page({}));
    const chooser = await screen.findByLabelText("Tuyến muốn mô phỏng");
    await screen.findByRole("option", { name: "Tuyến #7 · Minh · đã xong · 1 điểm" });
    const user = userEvent.setup();
    await user.selectOptions(chooser, "RT-7");
    expect(await screen.findByText("Đang xem mô phỏng")).toBeInTheDocument();
    expect(simulateTripRun).toHaveBeenCalledWith("RT-7", expect.objectContaining({ startAt: "2026-12-20T02:00:00Z" }));
    expect(screen.getAllByText("RT-7-A").length).toBeGreaterThan(0);
    for (const name of [/Đặt lại chuyến/, /Xoá chuyến/, /Gửi GPS/])
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Chạy mô phỏng" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Bỏ chọn tuyến" }));
    await waitFor(() => expect(screen.getAllByText("TRIP_101-A").length).toBeGreaterThan(0));
    expect(screen.queryByText("Đang xem mô phỏng")).not.toBeInTheDocument();
  });

  it("chuyến của điều phối không hiện nút luôn bị máy chủ từ chối", async () => {
    render(page({ openTripId: "RT-7" }));
    await screen.findAllByText("RT-7-A");
    for (const name of [/Đặt lại chuyến/, /Xoá chuyến/, /Gửi GPS/])
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Tuyến muốn mô phỏng")).not.toBeInTheDocument();
  });

  it("chuyến đã hủy ghi tiếng Việt, không có giờ tới", async () => {
    getTripStatus.mockResolvedValue(
      statusOf("RT-7", {
        status: "CANCELLED",
        remaining_stops: [],
        current_next_stop: "COMPLETED_ALL",
        stops: [{ order_id: "RT-7-A", status: "CANCELLED" }],
      }),
    );
    render(page({ openTripId: "RT-7" }));
    expect(await screen.findByText("Chuyến đã hủy")).toBeInTheDocument();
    expect(screen.queryByText(/12.3 phút/)).not.toBeInTheDocument();
    expect(screen.queryByText("COMPLETED_ALL")).not.toBeInTheDocument();
    expect(screen.queryByText("Đúng giờ")).not.toBeInTheDocument();
  });

  it("điểm giao thất bại vẫn được đếm trong tiến độ", async () => {
    getTripStatus.mockResolvedValue(
      statusOf("RT-7", {
        completed_stops: ["A"],
        remaining_stops: ["C"],
        current_next_stop: "C",
        stops: [
          { order_id: "A", status: "COMPLETED" },
          { order_id: "B", status: "FAILED" },
          { order_id: "C", status: "PENDING" },
        ],
      }),
    );
    render(page({ openTripId: "RT-7" }));
    expect(await screen.findByText(/Đã giao 1\/3 điểm/)).toHaveTextContent("1 điểm thất bại");
    expect(screen.getByText("Giao thất bại")).toBeInTheDocument();
  });

  it("mở chuyến khác từ ô tìm nhanh thì trang chuyển theo", async () => {
    const view = render(page({ openTripId: "RT-7", openTripTurn: 1 }));
    await screen.findAllByText("RT-7-A");
    view.rerender(page({ openTripId: "RT-8", openTripTurn: 2 }));
    expect((await screen.findAllByText("RT-8-A")).length).toBeGreaterThan(0);
  });
});
