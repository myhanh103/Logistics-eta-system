import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import MultiVehicleRoutingPage from "../MultiVehicleRoutingPage";
import { listOrders } from "../../services/ordersApi";
import { listShippers } from "../../services/shipperManagementApi";
import { planMultiVehicleRoutes } from "../../services/vrpApi";

vi.mock("../../services/ordersApi", () => ({ listOrders: vi.fn() }));
vi.mock("../../services/shipperManagementApi", () => ({ listShippers: vi.fn() }));
vi.mock("../../services/vrpApi", () => ({ planMultiVehicleRoutes: vi.fn() }));

const SAMPLE_ORDERS = [
  {
    order_id: 1,
    order_code: "ORD-0001",
    customer_name: "KH1",
    delivery_address: "Quận 1",
    items: [{ item_name: "Hàng", quantity: 1, weight_kg: 3 }],
  },
];

const SAMPLE_SHIPPERS = [{ shipper_id: 1, full_name: "SHIP1", status: "AVAILABLE" }];

function renderWithQueryClient(ui) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>);
}

describe("MultiVehicleRoutingPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listShippers.mockResolvedValue(SAMPLE_SHIPPERS);
  });

  it("hiện danh sách đơn đã xác nhận", async () => {
    listOrders.mockResolvedValueOnce(SAMPLE_ORDERS);
    renderWithQueryClient(<MultiVehicleRoutingPage />);

    await waitFor(() => {
      expect(screen.getByText("ORD-0001")).toBeInTheDocument();
    });
  });

  it("chọn đơn rồi phân tuyến gọi planMultiVehicleRoutes với order id đã chọn", async () => {
    listOrders.mockResolvedValue(SAMPLE_ORDERS);
    planMultiVehicleRoutes.mockResolvedValueOnce({ created_routes: [], failed_groups: [], unassigned_order_codes: [] });
    renderWithQueryClient(<MultiVehicleRoutingPage />);

    await waitFor(() => screen.getByText("ORD-0001"));
    const user = userEvent.setup();
    await user.click(screen.getByLabelText("Chọn đơn ORD-0001"));
    await user.click(screen.getByRole("button", { name: /Phân tuyến/i }));

    await waitFor(() =>
      expect(planMultiVehicleRoutes).toHaveBeenCalledWith(
        expect.objectContaining({ orderIds: [1], depot: { lat: 10.7769, lng: 106.7009 } }),
      ),
    );
  });
});
