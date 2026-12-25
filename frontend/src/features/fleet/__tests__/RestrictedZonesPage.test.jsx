import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import RestrictedZonesPage from "../RestrictedZonesPage";
import { createZone, deleteZone, listZones } from "../zonesApi";

vi.mock("../zonesApi", () => ({
  listZones: vi.fn(),
  createZone: vi.fn(),
  deleteZone: vi.fn(),
}));

vi.mock("@/features/places/placesApi", () => ({
  suggestPlaces: vi.fn(async () => ({
    results: [{ name: "Phường Bến Nghé", detail: "", lat: 10.8, lng: 106.7, exact: false }],
    online: true,
  })),
}));
vi.mock("@/shared/map/OpenGisMap", () => ({ default: () => null }));

const SAMPLE_ZONES = [
  {
    zone_id: 1,
    name: "Khu cấm xe tải Q1",
    vehicle_types: ["TRUCK"],
    center_lat: 10.78,
    center_lng: 106.7,
    radius_m: 500,
    note: "Biển cấm tải giờ cao điểm",
  },
];

function renderWithQueryClient(ui) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>);
}

describe("RestrictedZonesPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("hiện danh sách khu vực cấm", async () => {
    listZones.mockResolvedValueOnce(SAMPLE_ZONES);
    renderWithQueryClient(<RestrictedZonesPage />);

    await waitFor(() => {
      expect(screen.getByText("Khu cấm xe tải Q1")).toBeInTheDocument();
    });
  });

  it("thêm khu vực mới gọi createZone với dữ liệu đã nhập", async () => {
    listZones.mockResolvedValue(SAMPLE_ZONES);
    createZone.mockResolvedValueOnce({ ...SAMPLE_ZONES[0], zone_id: 2, name: "Khu mới" });
    renderWithQueryClient(<RestrictedZonesPage />);

    await waitFor(() => screen.getByText("Khu cấm xe tải Q1"));
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Tên khu vực"), "Khu mới");
    await user.type(screen.getByLabelText("Tâm khu vực"), "bến nghé");
    await user.click(await screen.findByRole("option"));
    await user.click(screen.getByRole("button", { name: /Thêm khu vực/i }));

    await waitFor(() =>
      expect(createZone).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "Khu mới",
          vehicle_types: ["TRUCK"],
          radius_m: 500,
          center_lat: 10.8,
          center_lng: 106.7,
        }),
      ),
    );
  });

  it("xoá khu vực gọi deleteZone", async () => {
    listZones.mockResolvedValue(SAMPLE_ZONES);
    deleteZone.mockResolvedValueOnce(null);
    renderWithQueryClient(<RestrictedZonesPage />);

    await waitFor(() => screen.getByText("Khu cấm xe tải Q1"));
    const user = userEvent.setup();
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    await user.click(screen.getByRole("button", { name: /Xoá/i }));
    expect(deleteZone).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: /Xoá/i }));

    await waitFor(() => expect(deleteZone).toHaveBeenCalledWith(1));
    confirm.mockRestore();
  });
});
