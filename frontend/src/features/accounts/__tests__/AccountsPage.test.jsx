import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AccountsPage from "../AccountsPage";
import { createUser, listUsers, setUserActive } from "../usersApi";

vi.mock("../usersApi", () => ({
  listUsers: vi.fn(),
  createUser: vi.fn(),
  resetPassword: vi.fn(),
  setUserActive: vi.fn(),
}));

const user = (user_id, full_name, role, extra = {}) => ({
  user_id,
  full_name,
  username: `u${user_id}`,
  role,
  is_active: true,
  pending_approval: false,
  ...extra,
});
const USERS = [
  user(1, "Admin", "admin"),
  user(2, "Lê Hai", "manager"),
  user(3, "Trần Khoá", "shipper", { is_active: false }),
  user(4, "Phạm Mới", "shipper", { is_active: false, pending_approval: true }),
];

const open = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AccountsPage user={{ id: 1 }} />
    </QueryClientProvider>,
  );
const row = async (name) => within((await screen.findByText(name)).closest("tr"));
const names = () =>
  screen
    .getAllByRole("row")
    .slice(1)
    .map((r) => r.querySelector("td").textContent);

describe("AccountsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listUsers.mockResolvedValue(USERS);
  });

  it("tách chờ duyệt khỏi đã khoá, mỗi loại một nút", async () => {
    open();
    const locked = await row("Trần Khoá");
    const pending = await row("Phạm Mới");
    expect(locked.getByText("Đã khoá")).toBeInTheDocument();
    expect(locked.getByRole("button", { name: "Mở khoá" })).toBeInTheDocument();
    expect(pending.getByText("Chờ duyệt")).toBeInTheDocument();
    await userEvent.click(pending.getByRole("button", { name: "Duyệt" }));
    expect(setUserActive.mock.calls[0]).toEqual([4, true]);
  });

  it("lọc ngay trên trang theo tên, vai trò, trạng thái", async () => {
    open();
    await screen.findByText("Lê Hai");
    await userEvent.type(screen.getByLabelText("Tìm tên"), "le hai");
    expect(names()).toEqual(["Lê Hai"]);
    await userEvent.clear(screen.getByLabelText("Tìm tên"));
    await userEvent.selectOptions(screen.getByLabelText("Lọc vai trò"), "shipper");
    expect(names()).toEqual(["Trần Khoá", "Phạm Mới"]);
    await userEvent.selectOptions(screen.getByLabelText("Lọc trạng thái"), "pending");
    expect(names()).toEqual(["Phạm Mới"]);
    await userEvent.type(screen.getByLabelText("Tìm tên"), "không có");
    expect(screen.getByText("Không có tài khoản nào khớp bộ lọc.")).toBeInTheDocument();
  });

  it("tạo xong báo thành công và nhắc phải đổi mật khẩu", async () => {
    createUser.mockResolvedValue({});
    open();
    await userEvent.type(await screen.findByLabelText("Họ tên"), "Vũ Ba");
    await userEvent.type(screen.getByLabelText("Tên đăng nhập"), "vuba");
    await userEvent.type(screen.getByLabelText("Mật khẩu (từ 8 ký tự)"), "12345678");
    await userEvent.click(screen.getByRole("button", { name: "Tạo tài khoản" }));
    expect(await screen.findByText(/Đã tạo tài khoản vuba/)).toHaveTextContent("đổi mật khẩu");
  });
});
