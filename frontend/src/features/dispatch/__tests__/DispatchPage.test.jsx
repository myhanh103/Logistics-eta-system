import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import DispatchPage from "../DispatchPage";
import {
  decideReoptSuggestion,
  listAuditLog,
  listExceptions,
  listReoptSuggestions,
  listRoutes,
  resolveException,
} from "../dispatchApi";

vi.mock("../dispatchApi", () => ({
  listRoutes: vi.fn(),
  listReoptSuggestions: vi.fn(),
  decideReoptSuggestion: vi.fn(),
  listExceptions: vi.fn(),
  resolveException: vi.fn(),
  listAuditLog: vi.fn(),
  getEtaHistory: vi.fn(),
  downloadRouteGpx: vi.fn(),
}));

function renderPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <DispatchPage />
    </QueryClientProvider>,
  );
}

describe("DispatchPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listRoutes.mockResolvedValue([{ route_id: 5, shipper_name: "An", status: "IN_PROGRESS" }]);
  });

  it("duyệt đề xuất chỉ gọi API sau khi xác nhận, và hiện lỗi 409 từ server", async () => {
    listReoptSuggestions.mockResolvedValue([
      {
        suggestion_id: 9,
        status: "PENDING",
        reason: "Đổi thứ tự",
        improvement_s: 120,
        created_at: null,
        current_sequence: ["A", "B"],
        proposed_sequence: ["B", "A"],
      },
    ]);
    decideReoptSuggestion.mockRejectedValue(new Error("Đề xuất đã được xử lý trước đó"));
    const user = userEvent.setup();
    renderPage();

    await screen.findByRole("option", { name: /Tuyến #5/ });
    await user.selectOptions(screen.getByLabelText("Chọn tuyến"), "5");
    const approve = await screen.findByRole("button", { name: /Duyệt/ });

    vi.spyOn(window, "confirm").mockReturnValueOnce(false);
    await user.click(approve);
    expect(decideReoptSuggestion).not.toHaveBeenCalled();

    vi.spyOn(window, "confirm").mockReturnValueOnce(true);
    await user.click(approve);
    expect(decideReoptSuggestion).toHaveBeenCalledWith("5", 9, true);
    expect(await screen.findByText("Đề xuất đã được xử lý trước đó")).toBeInTheDocument();
  });

  it("tab Nhật ký: có tên người làm, hành động tiếng Việt, lọc và xem thêm", async () => {
    const line = (audit_id, extra) => ({
      audit_id,
      actor_user_id: 5,
      actor_name: "Lê Hai",
      action: "USER_LOCKED",
      entity_type: "user",
      entity_id: 17,
      detail: "ship1",
      created_at: null,
      ...extra,
    });
    const page = Array.from({ length: 50 }, (_, i) => line(100 - i));
    listAuditLog.mockResolvedValueOnce(page);
    const user = userEvent.setup();
    renderPage();
    await user.click(screen.getByRole("tab", { name: "Nhật ký" }));
    expect((await screen.findAllByText("Lê Hai"))[0]).toBeInTheDocument();
    expect(screen.getAllByText("Khoá tài khoản")[0]).toBeInTheDocument();
    expect(screen.getAllByText("Tài khoản #17")[0]).toBeInTheDocument();
    expect(screen.queryByText("USER_LOCKED")).toBeNull();

    listAuditLog.mockResolvedValueOnce([line(50, { actor_user_id: null, actor_name: null, action: "VIEC_LA" })]);
    await user.click(screen.getByRole("button", { name: "Xem thêm" }));
    expect(listAuditLog).toHaveBeenLastCalledWith({ entity_type: "", actor: "", before_id: 51, limit: 50 });
    expect(await screen.findByText("Hệ thống")).toBeInTheDocument();
    expect(screen.getByText("VIEC_LA")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Xem thêm" })).toBeNull();

    listAuditLog.mockResolvedValue([]);
    await user.selectOptions(screen.getByLabelText("Lọc đối tượng"), "vehicle");
    await user.type(screen.getByLabelText("Tìm người làm"), "Hai{Enter}");
    expect(listAuditLog).toHaveBeenLastCalledWith({
      entity_type: "vehicle",
      actor: "Hai",
      before_id: undefined,
      limit: 50,
    });
    expect(await screen.findByText("Không có dòng nhật ký nào khớp.")).toBeInTheDocument();
  });

  it("tab Sự cố: trạng thái rỗng và giải quyết sự cố", async () => {
    listExceptions.mockResolvedValueOnce([
      { exception_id: 3, route_id: 5, category: "GPS_LOST", note: "mất sóng", created_at: null },
    ]);
    resolveException.mockRejectedValue(new Error("Sự cố đã được xử lý"));
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    renderPage();

    await user.click(screen.getByRole("tab", { name: /Sự cố/ }));
    expect(await screen.findByText("Mất tín hiệu GPS")).toBeInTheDocument();
    listExceptions.mockResolvedValue([]);
    await user.click(screen.getByRole("button", { name: /Đã xử lý/ }));
    expect(resolveException).toHaveBeenCalledWith(3);
    await waitFor(() => expect(screen.getByText("Không có sự cố nào đang mở.")).toBeInTheDocument());
  });
});
