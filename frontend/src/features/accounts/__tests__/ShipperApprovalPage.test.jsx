import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";

import ShipperApprovalPage from "../ShipperApprovalPage";
import { listPendingShippers, rejectShipper } from "../shipperApprovalApi";

vi.mock("../shipperApprovalApi", () => ({
  listPendingShippers: vi.fn(),
  approveShipper: vi.fn(),
  rejectShipper: vi.fn(),
}));

it("từ chối phải hỏi lại, vì tài khoản sẽ bị xoá", async () => {
  listPendingShippers.mockResolvedValue([
    { user_id: 9, full_name: "Phạm Mới", username: "moi", shipper: { shipper_id: 4, vehicle_id: "XM" } },
  ]);
  rejectShipper.mockResolvedValue(null);
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ShipperApprovalPage />
    </QueryClientProvider>,
  );
  const reject = await screen.findByRole("button", { name: "Từ chối" });
  await userEvent.click(reject);
  expect(confirm.mock.calls[0][0]).toMatch(/Phạm Mới.*xoá/s);
  expect(rejectShipper).not.toHaveBeenCalled();
  await userEvent.click(reject);
  await waitFor(() => expect(rejectShipper.mock.calls[0][0]).toBe(4));
});
