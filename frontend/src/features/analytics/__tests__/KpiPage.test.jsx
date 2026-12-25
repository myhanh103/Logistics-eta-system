import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";

import KpiPage from "../KpiPage";
import { getKpi } from "../kpiApi";

vi.mock("../kpiApi", () => ({ getKpi: vi.fn() }));

const none = { mae_min: null, within_5_min: null, within_10_min: null };
const EMPTY = {
  min_sample: 30,
  deliveries: { delivered: 0, failed: 0, success_rate: null, with_deadline: 0, late: 0, on_time_rate: null },
  failure_reasons: [],
  eta: { samples: 0, first: none, last: none, alerts: { precision: null, recall: null } },
  data_quality: { eta_updates: 0, fallback_rate: null },
  load: { routes: 0, rate: null, vehicles: [] },
  dispatch: { approved: 0, rejected: 0, waiting: 0 },
  daily: [{ date: "2026-12-22", delivered: 0, failed: 0, late: 0 }],
};

const show = (data) => {
  getKpi.mockResolvedValue(data);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <KpiPage />
    </QueryClientProvider>,
  );
};

it("không có dữ liệu thì nói rõ, không hiện 0%", async () => {
  show(EMPTY);
  expect(await screen.findByText(/Chưa có đơn nào giao xong/)).toBeInTheDocument();
  expect(screen.queryByText("0%")).not.toBeInTheDocument();
});

it("hiện tỉ lệ kèm số mẫu và nhắc khi còn ít", async () => {
  show({
    ...EMPTY,
    deliveries: { delivered: 4, failed: 1, success_rate: 0.8, with_deadline: 4, late: 1, on_time_rate: 0.75 },
    daily: [{ date: "2026-12-22", delivered: 4, failed: 1, late: 1 }],
  });
  expect(await screen.findByText("75%")).toBeInTheDocument();
  expect(screen.getByText(/4 đơn có hạn, còn ít/)).toBeInTheDocument();
});

it("hiện tỉ lệ sử dụng tải theo từng xe", async () => {
  const van = { plate_number: "59C-1", vehicle_type: "VAN", routes: 2, load_kg: 90, capacity_kg: 200, rate: 0.45 };
  show({ ...EMPTY, load: { routes: 2, rate: 0.45, vehicles: [van] } });
  expect(await screen.findByText("59C-1 (2 tuyến)")).toBeInTheDocument();
  expect(screen.getAllByText("45%")).toHaveLength(2);
});
