import { beforeEach, describe, expect, it, vi } from "vitest";
import { button, openExtPage, sent, settle, text, toastText } from "@/test/extPage";

const ME = {
  user_id: 7,
  role: "customer",
  full_name: "Khách A",
  customer: { address: "Chợ Bến Thành", lat: 10.7769, lng: 106.7009 },
};
const DROP = { name: "Quận 3", detail: "TP.HCM", lat: 10.7869, lng: 106.6959, exact: true };
const $ = (id) => document.getElementById(id);

function customerServer(overrides = {}) {
  return async (method, path, body, headers) => {
    const key = `${method} ${path.split("?")[0]}`;
    if (overrides[key]) return overrides[key](body, headers);
    if (key === "POST /address-check") return settle(5).then(() => [{ status: "ok", note: "" }]);
    if (key === "GET /places/suggest") return { results: [DROP], online: true };
    if (key === "POST /route-options") return { options: [], note: "Chưa có đường" };
    if (key === "POST /orders") return settle(5).then(() => ({ order_id: 1, shipper: null }));
    return [];
  };
}
const open = (overrides) => openExtPage("customer", { me: ME, server: customerServer(overrides) });

async function chooseDrop() {
  $("a-to").value = "Quận 3";
  $("a-to").dispatchEvent(new Event("input"));
  await settle(400);
  document.querySelector("#a-to-list [data-i]").dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
  await settle(30);
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe("đặt đơn không bị trùng", () => {
  it("bấm đúp chỉ gửi một đơn và khoá nút ngay", async () => {
    const { calls } = await open();
    await chooseDrop();
    $("b-order").click();
    expect($("b-order").disabled).toBe(true);
    $("b-order").onclick();
    await settle(60);
    expect(sent(calls, "POST", "/orders")).toHaveLength(1);
    expect(button("Đặt giao ngay").disabled).toBe(false);
  });

  it("rớt phản hồi rồi gửi lại thì dùng đúng Idempotency-Key cũ; đơn sau dùng key mới", async () => {
    let lost = true;
    const { calls } = await open({
      "POST /orders": () => {
        if (lost) throw new Error("rớt mạng");
        return { order_id: 1, shipper: null };
      },
    });
    await chooseDrop();
    $("b-order").click();
    await settle(60);
    lost = false;
    $("b-order").click();
    await settle(60);
    await chooseDrop();
    $("b-order").click();
    await settle(60);
    const keys = sent(calls, "POST", "/orders").map((c) => c.headers["Idempotency-Key"]);
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBe(keys[0]);
    expect(keys[2]).not.toBe(keys[0]);
  });

  it("sửa nội dung rồi gửi lại là đơn khác, không trả về đơn cũ", async () => {
    const { calls } = await open({
      "POST /orders": () => {
        throw new Error("rớt mạng");
      },
    });
    await chooseDrop();
    $("b-order").click();
    await settle(60);
    $("o-item").value = "Bánh kem";
    $("b-order").click();
    await settle(60);
    const [a, b] = sent(calls, "POST", "/orders").map((c) => c.headers["Idempotency-Key"]);
    expect(b).not.toBe(a);
    expect(toastText()).not.toContain("Failed to fetch");
  });
});

describe("form đặt đơn", () => {
  const send = async () => {
    $("b-order").click();
    await settle(60);
  };

  it("gửi kèm người nhận và lời dặn, bỏ trống thì không gửi", async () => {
    const { calls } = await open();
    await chooseDrop();
    await send();
    expect(sent(calls, "POST", "/orders")[0].body).not.toHaveProperty("recipient_phone");
    await chooseDrop();
    $("o-to-name").value = "Chị Lan";
    $("o-to-phone").value = "0912345678";
    $("o-note").value = "Tầng 5";
    await send();
    expect(sent(calls, "POST", "/orders")[1].body).toMatchObject({
      recipient_name: "Chị Lan",
      recipient_phone: "0912345678",
      note: "Tầng 5",
    });
  });

  it.each([
    ["o-qty", "0", "Số lượng"],
    ["o-qty", "", "Số lượng"],
    ["o-qty", "2.5", "Số lượng"],
    ["o-kg", "-5", "Cân nặng"],
    ["o-item", "   ", "Tên hàng"],
  ])("ô %s = '%s' bị chặn, nói rõ ô nào và đưa con trỏ tới đó", async (id, value, said) => {
    const { calls } = await open();
    await chooseDrop();
    $(id).value = value;
    await send();
    expect(sent(calls, "POST", "/orders")).toHaveLength(0);
    expect(toastText()).toContain(said);
    expect(document.activeElement.id).toBe(id);
  });

  it("tải lại trang còn nguyên đơn đang nhập, gửi xong thì xoá", async () => {
    await open();
    $("o-item").value = "Bánh kem";
    $("o-item").dispatchEvent(new Event("input", { bubbles: true }));
    await chooseDrop();
    const page = await open();
    expect($("a-to").value).toBe("Quận 3, TP.HCM");
    expect(sent(page.calls, "POST", "/route-options")).toHaveLength(1);
    $("o-note").value = "Tầng 5";
    $("o-note").dispatchEvent(new Event("input", { bubbles: true }));
    const { calls } = await open();
    expect([$("a-to").value, $("o-item").value, $("o-note").value]).toEqual(["Quận 3, TP.HCM", "Bánh kem", "Tầng 5"]);
    await send();
    expect(sent(calls, "POST", "/orders")[0].body).toMatchObject({ lat: DROP.lat, note: "Tầng 5" });
    await open();
    expect([$("a-to").value, $("o-note").value]).toEqual(["", ""]);
  });

  it("rớt mạng, tải lại rồi gửi lại vẫn cùng một key", async () => {
    let lost = true;
    const server = {
      "POST /orders": () => {
        if (lost) throw new Error("rớt mạng");
        return { order_id: 1, shipper: null };
      },
    };
    const first = await open(server);
    await chooseDrop();
    await send();
    lost = false;
    const second = await open(server);
    await send();
    const key = ({ calls }) => sent(calls, "POST", "/orders")[0].headers["Idempotency-Key"];
    expect(key(second)).toBe(key(first));
  });

  it("đăng xuất xoá bản nháp; người khác dùng chung máy không thấy", async () => {
    await open();
    $("o-note").value = "Nhà riêng";
    $("o-note").dispatchEvent(new Event("input", { bubbles: true }));
    expect(JSON.stringify(localStorage)).toContain("Nhà riêng");
    try {
      $("b-logout").click();
    } catch (error) {
      expect(error).toBeInstanceOf(Error);
    }
    expect(JSON.stringify(localStorage)).not.toContain("Nhà riêng");
  });

  it("đặt xong con trỏ về danh sách đơn", async () => {
    await open();
    await chooseDrop();
    await send();
    expect(document.activeElement.textContent).toBe("Đơn của tôi");
  });
});

describe("thẻ đơn", () => {
  const order = (extra) => ({
    order_id: 1,
    order_code: "ORD000001",
    status: "CONFIRMED",
    pickup_lat: 10.7,
    waiting_for_pickup: true,
    pickup_address: "A",
    delivery_address: "B",
    items: [{ item_name: "Hàng", quantity: 1 }],
    progress: [],
    shipper: null,
    ...extra,
  });

  it("hàng quá nặng thì nói lý do thay vì hứa gán ngay", async () => {
    await open({ "GET /orders": () => [order({ waiting_note: "Hàng nặng 500 kg, vượt sức chở" })] });
    expect(text()).toContain("Hàng nặng 500 kg");
    expect(text()).not.toContain("gán ngay");
  });

  it("đơn đã giao ghi giờ và tên shipper; đơn không hạn không có nhãn đúng/trễ", async () => {
    await open({
      "GET /orders": () => [
        order({ status: "DELIVERED", delivered: { at: "2026-12-22T15:33:00Z", shipper_name: "Shipper Hai" } }),
        order({ status: "IN_DELIVERY", deadline: null, eta: { eta_min: 40, delay_risk: "on_time" } }),
      ],
    });
    expect(text()).toMatch(/Đã giao lúc 22:33.*Shipper Hai/);
    expect(text()).not.toContain("Đúng hạn");
  });
});

it("bị đá khỏi phiên thì để lại lý do cho trang đăng nhập", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  await open({
    "GET /orders": () => {
      throw { status: 401, detail: "Tài khoản đã bị khoá" };
    },
  });
  expect(sessionStorage.getItem("logout_reason")).toBe("Tài khoản đã bị khoá");
});

describe("hạn giao", () => {
  const localTime = (minutes) => {
    const d = new Date(Date.now() + minutes * 60000);
    return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  };
  const roads = { options: [{ route_id: "a", recommended: true, distance_km: 5, duration_min: 30, geometry: null }] };

  it("gửi hạn giao kèm múi giờ; bỏ trống thì không gửi", async () => {
    const { calls } = await open();
    await chooseDrop();
    $("b-order").click();
    await settle(60);
    expect(sent(calls, "POST", "/orders")[0].body).not.toHaveProperty("deadline");
    await chooseDrop();
    const due = localTime(120);
    $("o-due").value = due;
    $("b-order").click();
    await settle(60);
    expect(sent(calls, "POST", "/orders")[1].body.deadline).toBe(new Date(due).toISOString());
  });

  it("hạn đã qua thì báo tại ô, không gửi đơn", async () => {
    const { calls } = await open();
    await chooseDrop();
    $("o-due").value = localTime(-10);
    $("b-order").click();
    await settle(60);
    expect(toastText()).toContain("Hạn giao phải ở tương lai");
    expect(document.activeElement.id).toBe("o-due");
    expect(sent(calls, "POST", "/orders")).toHaveLength(0);
  });

  it("hạn ngắn hơn thời gian chạy đường thì hỏi lại", async () => {
    const { calls, confirm } = await open({ "POST /route-options": () => roads });
    await chooseDrop();
    $("o-due").value = localTime(20);
    confirm.mockReturnValueOnce(false);
    $("b-order").click();
    await settle(60);
    expect(confirm.mock.calls[0][0]).toContain("khoảng 30 phút");
    expect(sent(calls, "POST", "/orders")).toHaveLength(0);
  });
});
