import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import MultiVehicleRoutingPage from "../MultiVehicleRoutingPage";
import { dispatchOrder, listOrders } from "../ordersApi";
import { listShippers } from "@/features/accounts/shipperManagementApi";
import { decideDispatch, listDispatchDecisions, proposeDispatch } from "../vrpApi";

vi.mock("../ordersApi", () => ({ listOrders: vi.fn(), dispatchOrder: vi.fn() }));
vi.mock("@/features/accounts/shipperManagementApi", () => ({ listShippers: vi.fn() }));
vi.mock("../vrpApi", () => ({
  proposeDispatch: vi.fn(),
  decideDispatch: vi.fn(),
  listDispatchDecisions: vi.fn(),
}));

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
    listDispatchDecisions.mockResolvedValue([]);
  });

  it("hiện danh sách đơn đã xác nhận", async () => {
    listOrders.mockResolvedValueOnce(SAMPLE_ORDERS);
    renderWithQueryClient(<MultiVehicleRoutingPage />);

    await waitFor(() => {
      expect(screen.getByText("ORD-0001")).toBeInTheDocument();
    });
  });

  it("nói rõ ai đang tạm nghỉ, không tính vào số người rảnh", async () => {
    listOrders.mockResolvedValue(SAMPLE_ORDERS);
    listShippers.mockResolvedValue([
      { ...SAMPLE_SHIPPERS[0], accepting: 1 },
      { shipper_id: 2, full_name: "SHIP2", status: "AVAILABLE", accepting: 0 },
    ]);
    renderWithQueryClient(<MultiVehicleRoutingPage />);
    expect(await screen.findByRole("button", { name: "SHIP2 (đang nghỉ)" })).toBeInTheDocument();
    expect(await screen.findByText("1 shipper đang rảnh")).toBeInTheDocument();
  });

  it("đơn có điểm lấy hàng không nằm trong bảng chia tuyến từ kho, bấm được tìm lại shipper", async () => {
    listOrders.mockResolvedValue([
      { ...SAMPLE_ORDERS[0], order_id: 9, order_code: "ORD-0009", waiting_for_pickup: true, pickup_lat: 10.77 },
    ]);
    dispatchOrder.mockResolvedValue({});
    renderWithQueryClient(<MultiVehicleRoutingPage />);
    expect(await screen.findByText("ORD-0009")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Tìm lại ngay" }));
    expect(dispatchOrder.mock.calls[0][0]).toBe(9);
  });

  it("đơn giao lại (hàng đã rời người gửi) chọn được để chia tuyến", async () => {
    listOrders.mockResolvedValue([{ ...SAMPLE_ORDERS[0], pickup_lat: 10.77, waiting_for_pickup: false }]);
    renderWithQueryClient(<MultiVehicleRoutingPage />);
    expect(await screen.findByLabelText("Chọn đơn ORD-0001")).toBeInTheDocument();
  });

  it("đơn không còn chờ thì tự rời khỏi phần đã chọn", async () => {
    listOrders.mockResolvedValueOnce(SAMPLE_ORDERS).mockResolvedValue([]);
    renderWithQueryClient(<MultiVehicleRoutingPage />);
    const user = userEvent.setup();
    await user.click(await screen.findByLabelText("Chọn đơn ORD-0001"));
    expect(screen.getByRole("button", { name: /1 đơn/ })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: /Làm mới/ }));
    await waitFor(() => expect(screen.queryByText("ORD-0001")).not.toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /1 đơn/ })).not.toBeInTheDocument();
  });

  it("đề xuất còn chờ duyệt mở lại được từ lịch sử và bỏ được", async () => {
    const summary = { late_orders: 0, unassigned: 0, travel_min: 12, longest_route_min: 14 };
    listOrders.mockResolvedValue([]);
    listDispatchDecisions.mockResolvedValue([
      {
        decision_id: 12,
        kind: "ASSIGN",
        status: "PROPOSED",
        expected: summary,
        actual: null,
        proposal: {
          reasons: ["Ít trễ hơn"],
          summary,
          rejected_option: { method: "Chia theo góc", summary },
          confidence: "low",
          confidence_note: "OSRM không phản hồi",
          warnings: [],
          unassigned: [],
          routes: [],
        },
      },
    ]);
    decideDispatch.mockResolvedValue({});
    renderWithQueryClient(<MultiVehicleRoutingPage />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Xem lại đề xuất #12" }));
    await user.click(screen.getByRole("button", { name: "Bỏ đề xuất" }));
    expect(decideDispatch).toHaveBeenCalledWith(12, false);
    await waitFor(() => expect(screen.queryByRole("button", { name: "Bỏ đề xuất" })).not.toBeInTheDocument());
  });

  it("đề xuất kèm lý do, chỉ tạo tuyến khi bấm duyệt", async () => {
    listOrders.mockResolvedValue(SAMPLE_ORDERS);
    const summary = { late_orders: 0, unassigned: 0, travel_min: 12, longest_route_min: 14 };
    proposeDispatch.mockResolvedValueOnce({
      decision_id: 7,
      reasons: ["Ít hơn 2 đơn trễ hạn so với chia theo góc quanh kho"],
      summary,
      rejected_option: { method: "chia theo góc quanh kho", summary: { ...summary, late_orders: 2 } },
      confidence: "low",
      confidence_note: "OSRM không phản hồi",
      warnings: [],
      unassigned: [],
      routes: [
        {
          shipper_id: 1,
          shipper_name: "SHIP1",
          score: 80,
          duration_min: 14,
          reasons: ["Xe A chở 3/30 kg"],
          trip_no: 1,
          start_at: "2026-12-22T04:46:00Z",
          stops: [{ order_id: 1, order_code: "ORD-0001", eta: "2026-12-22T05:00:00Z", wait_min: 0, late: false }],
          alternatives: [],
        },
        {
          shipper_id: 1,
          shipper_name: "SHIP1",
          score: 80,
          duration_min: 14,
          reasons: ["Về kho lấy hàng chạy tiếp"],
          trip_no: 2,
          start_at: "2026-12-22T05:30:00Z",
          stops: [{ order_id: 2, order_code: "ORD-0002", eta: "2026-12-22T05:40:00Z", wait_min: 25, late: false }],
          alternatives: [],
        },
      ],
    });
    decideDispatch.mockResolvedValueOnce({
      created_routes: [{ route_id: 9, shipper_name: "SHIP1", stops: [{}] }],
      failed_groups: [],
      unassigned_order_codes: [],
      unassigned: [],
    });
    renderWithQueryClient(<MultiVehicleRoutingPage />);

    await waitFor(() => screen.getByText("ORD-0001"));
    const user = userEvent.setup();
    await user.click(screen.getByLabelText("Chọn đơn ORD-0001"));
    await user.click(screen.getByRole("button", { name: /Đề xuất chia đơn/i }));

    expect(await screen.findByText(/Ít hơn 2 đơn trễ hạn/)).toBeInTheDocument();
    expect(proposeDispatch).toHaveBeenCalledWith(
      expect.objectContaining({ orderIds: [1], depot: { lat: 10.7769, lng: 106.7009 } }),
    );
    expect(decideDispatch).not.toHaveBeenCalled();
    expect(screen.getByText("Lượt 2")).toBeInTheDocument();
    expect(screen.getByText(/chờ 25 phút/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Duyệt và tạo 2 tuyến/i }));
    expect(await screen.findByText(/Đã tạo 1 tuyến/)).toBeInTheDocument();
    expect(decideDispatch).toHaveBeenCalledWith(7, true);
  });
});
