import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import VehicleManagementPage from "../VehicleManagementPage";
import { assignVehicle, createVehicle, listVehicles, unassignVehicle } from "../vehiclesApi";
import { listShippers } from "@/features/accounts/shipperManagementApi";

vi.mock("../vehiclesApi", () => ({
  listVehicles: vi.fn(),
  createVehicle: vi.fn(),
  updateVehicle: vi.fn(),
  deleteVehicle: vi.fn(),
  assignVehicle: vi.fn(),
  unassignVehicle: vi.fn(),
}));
vi.mock("@/features/accounts/shipperManagementApi", () => ({
  listShippers: vi.fn(),
}));

const SAMPLE_VEHICLES = [
  {
    vehicle_id: 1,
    plate_number: "59A1-11111",
    vehicle_type: "VAN",
    capacity_kg: 500,
    status: "ACTIVE",
    assigned_shipper_id: null,
    note: null,
  },
];

function renderWithQueryClient(ui) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>);
}

describe("VehicleManagementPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listShippers.mockResolvedValue([]);
  });

  it("hiện danh sách xe", async () => {
    listVehicles.mockResolvedValueOnce(SAMPLE_VEHICLES);
    renderWithQueryClient(<VehicleManagementPage />);

    await waitFor(() => {
      expect(screen.getByText("59A1-11111")).toBeInTheDocument();
    });
  });

  it("gỡ gán bị từ chối thì hiện lý do cạnh xe", async () => {
    listVehicles.mockResolvedValue([{ ...SAMPLE_VEHICLES[0], assigned_shipper_id: 5 }]);
    listShippers.mockResolvedValue([{ shipper_id: 5, full_name: "SHIP5" }]);
    unassignVehicle.mockRejectedValue(new Error("Xe đang chạy tuyến"));
    renderWithQueryClient(<VehicleManagementPage />);
    await userEvent.click(await screen.findByRole("button", { name: /Gỡ gán/ }));
    expect(await screen.findByText("Xe đang chạy tuyến")).toBeInTheDocument();
  });

  it("gán bị từ chối thì hiện lý do và ô chọn trở về trống", async () => {
    Element.prototype.hasPointerCapture ??= () => false;
    Element.prototype.scrollIntoView ??= () => {};
    listVehicles.mockResolvedValue(SAMPLE_VEHICLES);
    listShippers.mockResolvedValue([{ shipper_id: 5, full_name: "SHIP5" }]);
    assignVehicle.mockRejectedValue(new Error("Shipper đã có xe khác"));
    renderWithQueryClient(<VehicleManagementPage />);
    const box = await screen.findByRole("combobox", { name: "Gán shipper cho xe 59A1-11111" });
    const user = userEvent.setup();
    await user.click(box);
    await user.click(await screen.findByRole("option", { name: "SHIP5" }));
    expect(await screen.findByText("Shipper đã có xe khác")).toBeInTheDocument();
    expect(box).toHaveTextContent("Gán cho shipper…");
  });

  it("thêm xe mới gọi createVehicle với biển số đã nhập", async () => {
    listVehicles.mockResolvedValue(SAMPLE_VEHICLES);
    createVehicle.mockResolvedValueOnce({ ...SAMPLE_VEHICLES[0], vehicle_id: 2, plate_number: "59B2-22222" });
    renderWithQueryClient(<VehicleManagementPage />);

    await waitFor(() => screen.getByText("59A1-11111"));
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Biển số"), "59B2-22222");
    await user.click(screen.getByRole("button", { name: /Thêm xe/i }));

    await waitFor(() =>
      expect(createVehicle).toHaveBeenCalledWith(
        expect.objectContaining({ plate_number: "59B2-22222", vehicle_type: "MOTORBIKE" }),
      ),
    );
  });
});
