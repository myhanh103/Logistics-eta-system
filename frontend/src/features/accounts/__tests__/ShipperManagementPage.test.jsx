import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ShipperManagementPage from "../ShipperManagementPage";
import { listShippers, lockShipper, updateShipper } from "../shipperManagementApi";

vi.mock("../shipperManagementApi", () => ({
  listShippers: vi.fn(),
  lockShipper: vi.fn(),
  unlockShipper: vi.fn(),
  updateShipper: vi.fn(),
  getShipperWorkload: vi.fn(),
}));

const SAMPLE_SHIPPERS = [
  {
    shipper_id: 1,
    vehicle_id: "TRUCK_A",
    status: "AVAILABLE",
    full_name: "SHIP1",
    phone: "0900",
    is_active: 1,
    shift_hours: 8,
  },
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
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    await user.click(screen.getByRole("button", { name: /Khoá/i }));
    expect(lockShipper).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: /Khoá/i }));

    await waitFor(() => expect(lockShipper).toHaveBeenCalledWith(1));
    confirm.mockRestore();
  });

  it("phân biệt người đang nghỉ, người chờ duyệt và người bị khoá", async () => {
    const base = SAMPLE_SHIPPERS[0];
    listShippers.mockResolvedValue([
      { ...base, full_name: "NGHI", accepting: 0 },
      { ...base, shipper_id: 2, full_name: "MOI", is_active: 0, pending_approval: 1 },
      { ...base, shipper_id: 3, full_name: "KHOA", is_active: 0, pending_approval: 0 },
    ]);
    renderWithQueryClient(<ShipperManagementPage />);
    const row = async (name) => (await screen.findByText(name)).closest("tr");
    expect(within(await row("NGHI")).getByText("Đang nghỉ")).toBeInTheDocument();
    expect(within(await row("MOI")).getByText("Chờ duyệt")).toBeInTheDocument();
    expect(within(await row("MOI")).queryByRole("button", { name: /khoá/i })).toBeNull();
    expect(within(await row("KHOA")).getByText("Đã khoá")).toBeInTheDocument();
    expect(within(await row("KHOA")).getByRole("button", { name: "Mở khoá" })).toBeInTheDocument();
  });

  it("sửa được giờ làm tối đa của từng người", async () => {
    listShippers.mockResolvedValue(SAMPLE_SHIPPERS);
    updateShipper.mockResolvedValueOnce({});
    renderWithQueryClient(<ShipperManagementPage />);
    expect(await screen.findByText("8 giờ")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Sửa/i }));
    const input = screen.getByLabelText("Giờ làm tối đa một ngày");
    await user.clear(input);
    await user.type(input, "6");
    await user.click(screen.getByRole("button", { name: /Lưu/i }));
    await waitFor(() => expect(updateShipper).toHaveBeenCalledWith(1, expect.objectContaining({ shift_hours: 6 })));
  });
});
