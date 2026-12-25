import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ extApiRequest: vi.fn(), getToken: vi.fn(), setToken: vi.fn() }));
vi.mock("@/shared/api", () => api);

import ProfileDialog from "../ProfileDialog";

it("nạp số điện thoại đang có, lưu tên mới và cập nhật phiên", async () => {
  HTMLDialogElement.prototype.showModal ??= vi.fn();
  localStorage.setItem("logistics_eta_user", JSON.stringify({ id: 1, fullName: "Cũ", role: "manager" }));
  api.extApiRequest.mockImplementation(async (_path, opts) =>
    opts ? JSON.parse(opts.body) : { full_name: "Cũ", phone: "0901234567" },
  );
  const onSaved = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ProfileDialog user={{ id: 1, fullName: "Cũ", username: "ql", roleLabel: "Quản lý" }} onSaved={onSaved} />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(screen.getByLabelText("Số điện thoại").value).toBe("0901234567"));
  fireEvent.change(screen.getByLabelText("Họ và tên"), { target: { value: "Lê Mai" } });
  fireEvent.click(screen.getByText("Lưu"));
  await waitFor(() => expect(onSaved).toHaveBeenCalled());
  expect(JSON.parse(api.extApiRequest.mock.calls.at(-1)[1].body)).toEqual({ full_name: "Lê Mai", phone: "0901234567" });
  expect(JSON.parse(localStorage.getItem("logistics_eta_user"))).toMatchObject({ fullName: "Lê Mai", role: "manager" });
});
