import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ShipperManagementPage from "../ShipperManagementPage";
import { listShippers, lockShipper } from "../../services/shipperManagementApi";

vi.mock("../../services/shipperManagementApi", () => ({
  listShippers: vi.fn(),
  lockShipper: vi.fn(),
  unlockShipper: vi.fn(),
  updateShipper: vi.fn(),
  getShipperWorkload: vi.fn(),
}));

const SAMPLE_SHIPPERS = [
  { shipper_id: 1, vehicle_id: "TRUCK_A", status: "AVAILABLE", full_name: "SHIP1", phone: "0900", is_active: 1 },
];

function renderWithQueryClient(ui) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>);
}

describe("ShipperManagementPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("hiện danh sách shipper đang hoạt động", async () => {
    listShippers.mockResolvedValueOnce(SAMPLE_SHIPPERS);
    renderWithQueryClient(<ShipperManagementPage />);

    await waitFor(() => {
      expect(screen.getByText("SHIP1")).toBeInTheDocument();
    });
    expect(listShippers).toHaveBeenCalledWith(false);
  });

  it("bấm 'Khoá' gọi API khoá tài khoản rồi tải lại danh sách", async () => {
    listShippers.mockResolvedValue(SAMPLE_SHIPPERS);
    lockShipper.mockResolvedValueOnce({ is_active: false });
    renderWithQueryClient(<ShipperManagementPage />);

    await waitFor(() => screen.getByText("SHIP1"));
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Khoá/i }));

    await waitFor(() => expect(lockShipper).toHaveBeenCalledWith(1));
  });
});
