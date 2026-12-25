import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import TrafficDashboard from "../TrafficDashboard";
import { getTrafficSummary } from "../trafficApi";

vi.mock("../trafficApi", () => ({ getTrafficSummary: vi.fn() }));

const ROW = {
  segment_id: "SEG01",
  segment_name: "Đoạn 1",
  route_id: "R1",
  time_slot: "trua",
  avg_speed_kmh: 20,
  min_speed_kmh: 10,
  max_speed_kmh: 30,
  observation_count: 4,
};

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <TrafficDashboard />
    </QueryClientProvider>,
  );
}

describe("TrafficDashboard nhãn dữ liệu mô phỏng", () => {
  beforeEach(() => vi.clearAllMocks());

  it("hiện nhãn 'Dữ liệu mô phỏng' kèm tỷ lệ khi API báo is_simulated", async () => {
    getTrafficSummary.mockResolvedValue({
      total_records: 1,
      data: [ROW],
      source: "TRAFFIC_OBSERVATIONS_CSV",
      is_simulated: true,
      simulated_ratio: 1,
      data_source: "simulated",
      selection_reason: "ok",
    });
    renderPage();
    expect(await screen.findByText(/Dữ liệu mô phỏng/)).toBeInTheDocument();
    expect(screen.getByText(/100%/)).toBeInTheDocument();
  });

  it("không hiện nhãn khi dữ liệu không mô phỏng", async () => {
    getTrafficSummary.mockResolvedValue({
      total_records: 1,
      data: [ROW],
      source: "TRAFFIC_OBSERVATIONS_CSV",
      is_simulated: false,
      simulated_ratio: 0,
      data_source: "measured",
      selection_reason: "ok",
    });
    renderPage();
    expect(await screen.findByText("Đoạn 1")).toBeInTheDocument();
    expect(screen.queryByText(/Dữ liệu mô phỏng/)).not.toBeInTheDocument();
  });
});
