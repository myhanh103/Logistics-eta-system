import { expect, it } from "vitest";
import { button, openExtPage, sent, settle, toastText } from "@/test/extPage";

const ORDER = {
  order_id: 4,
  order_code: "ORD000004",
  status: "CONFIRMED",
  delivery_address: "Quận 3",
  items: [{ item_name: "Sách", quantity: 1 }],
};

it("hủy đơn mà bỏ trống lý do thì nói rõ đơn chưa được hủy", async () => {
  sessionStorage.clear();
  const { calls } = await openExtPage("staff", {
    me: { user_id: 1, role: "manager", full_name: "Quản lý" },
    server: async (method, path) => (path === "/orders" ? [ORDER] : []),
  });
  button("Hủy đơn").click();
  await settle(10);
  document.getElementById("dlg").close("ok");
  await settle(10);
  expect(toastText()).toContain("Đơn chưa được hủy");
  expect(sent(calls, "POST", "/orders/4/cancel")).toHaveLength(0);
});
