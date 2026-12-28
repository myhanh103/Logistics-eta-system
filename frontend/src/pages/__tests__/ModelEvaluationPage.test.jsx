import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ModelEvaluationPage from "../ModelEvaluationPage";
import { getModelMetrics } from "../../services/modelApi";
import { apiRequest } from "../../services/api";

vi.mock("../../services/modelApi", () => ({
  getModelMetrics: vi.fn(),
}));

vi.mock("../../services/api", async (importOriginal) => ({
  ...(await importOriginal()),
  apiRequest: vi.fn().mockRejectedValue(new Error("Research API unavailable")),
}));

const SAMPLE_METRICS = {
  version: "v3-ratio",
  trained_at: "2026-12-01T00:00:00Z",
  model_loaded: true,
  rows: 1200,
  rows_by_source: { measured: 1200 },
  reference: { osrm: true },
  metrics: {
    time_split: {
      overall: {
        baseline_route_mean: { mae_min: 18, within_10min_pct: 40, n: 1200 },
        rf_old_route_id: { mae_min: 12, within_10min_pct: 55, n: 1200 },
        rf_new_ratio: { mae_min: 7.5, within_10min_pct: 82, n: 1200 },
      },
      by_source: {},
      by_time_slot: {},
    },
    leave_one_route_out: {},
  },
  latest_benchmark: null,
};

function renderWithQueryClient(ui) {
  // retry: false để test lỗi không bị chờ qua nhiều lần thử lại.
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>);
}

describe("ModelEvaluationPage", () => {
  it("opens the research view by default", async () => {
    renderWithQueryClient(<ModelEvaluationPage />);

    await waitFor(() => {
      expect(apiRequest).toHaveBeenCalledWith("/model/research-metrics");
    });

    expect(getModelMetrics).not.toHaveBeenCalled();
  });

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("hiện skeleton khi đang tải, rồi hiện số liệu MAE sau khi có dữ liệu", async () => {
    getModelMetrics.mockResolvedValueOnce(SAMPLE_METRICS);
    renderWithQueryClient(<ModelEvaluationPage />);
    await userEvent.setup().click(screen.getByRole("button", { name: /Model v.n h.nh c./i }));

    await waitFor(() => {
      expect(screen.getAllByText(/7,5 phút|7.5 phút/).length).toBeGreaterThan(0);
    });

    expect(screen.getAllByText(/Đạt chuẩn/).length).toBeGreaterThan(0);
    expect(getModelMetrics).toHaveBeenCalledTimes(1);
  });

  it("hiện ErrorAlert khi API lỗi", async () => {
    getModelMetrics.mockRejectedValueOnce(new Error("Backend không phản hồi"));
    renderWithQueryClient(<ModelEvaluationPage />);
    await userEvent.setup().click(screen.getByRole("button", { name: /Model v.n h.nh c./i }));

    await waitFor(() => {
      expect(screen.getByText("Backend không phản hồi")).toBeInTheDocument();
    });
  });

  it("bấm nút 'Tải lại' gọi lại API đánh giá model", async () => {
    getModelMetrics.mockResolvedValue(SAMPLE_METRICS);
    renderWithQueryClient(<ModelEvaluationPage />);
    await userEvent.setup().click(screen.getByRole("button", { name: /Model v.n h.nh c./i }));

    await waitFor(() => expect(getModelMetrics).toHaveBeenCalledTimes(1));

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Tải lại/i }));

    await waitFor(() => expect(getModelMetrics).toHaveBeenCalledTimes(2));
  });
});
