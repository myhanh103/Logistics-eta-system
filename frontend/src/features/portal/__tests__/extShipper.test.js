import { beforeEach, describe, expect, it, vi } from "vitest";
import { button, openExtPage, sent, settle, submitDialog, text, toastText } from "@/test/extPage";

const ME = { user_id: 3, role: "shipper", full_name: "Shipper Hai" };
const PICK = { lat: 10.7769, lng: 106.7009 };
const stop = (n, extra = {}) => ({
  order_id: n,
  order_code: `ORD00000${n}`,
  seq: n,
  status: "PENDING",
  arrived_at: null,
  pickup_id: null,
  delivery_address: `Số ${n} Lê Lợi`,
  lat: 10.79,
  lng: 106.69,
  items: [{ item_name: "Bánh", quantity: 2, weight_kg: 1.5 }],
  note: null,
  recipient_name: null,
  recipient_phone: null,
  sender_name: "Khách A",
  sender_phone: "0901234567",
  deadline: null,
  route_choice: null,
  needs_code: false,
  ...extra,
});
const pickup = (id, extra = {}) => ({
  pickup_id: id,
  from_route_id: null,
  address: "Chợ Bến Thành",
  confirmed_at: null,
  ...PICK,
  ...extra,
});
const route = (extra = {}) => ({
  route_id: 1,
  trip_id: "RT-1",
  shipper_name: "Shipper Hai",
  vehicle_id: "XE",
  status: "IN_PROGRESS",
  depot_lat: 10.77,
  depot_lng: 106.7,
  stops: [stop(1)],
  pickups: [],
  open_alerts: [],
  answer_left_s: null,
  live: null,
  ...extra,
});
const live = (extra = {}) => ({
  last_timestamp: "2026-12-22T15:00:00Z",
  last_location: { lat: 10.7769, lng: 106.7009 },
  current_eta_min: 22.8,
  eta_to_last_stop_min: 22.8,
  remaining_distance_km: 8.1,
  delay_risk: "on_time",
  stop_etas: [],
  ...extra,
});

let state;
const gps = { ok: [], fail: [] };
const geolocation = {
  getCurrentPosition: vi.fn((ok) => gps.ok.push(ok)),
  watchPosition: vi.fn((ok) => gps.ok.push(ok)),
  clearWatch: vi.fn(),
};
const position = (lat, lng, at = Date.now()) => ({
  coords: { latitude: lat, longitude: lng, accuracy: 10, speed: 5 },
  timestamp: at,
});

function open(overrides = {}) {
  return openExtPage("shipper", {
    me: ME,
    geolocation,
    server: async (method, path, body) => {
      const key = `${method} ${path.split("?")[0]}`;
      if (overrides[key]) return overrides[key](body);
      if (key === "GET /routes") return structuredClone(state.routes);
      if (key === "GET /notifications") return state.notes;
      if (key === "GET /exceptions") return state.exceptions;
      if (key === "GET /auth/me")
        return { ...ME, shipper: { accepting: state.accepting, vehicle_id: "XE", vehicle: state.vehicle } };
      if (key === "POST /shippers/me/accepting") {
        state.accepting = body.accepting;
        return body;
      }
      return { ok: true };
    },
  });
}
const primary = () => document.querySelector(".shipper-primary button");

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.clearAllMocks();
  gps.ok.length = 0;
  state = {
    routes: [],
    notes: [],
    exceptions: [],
    accepting: true,
    vehicle: { plate_number: "59X1-1", vehicle_type: "VAN", capacity_kg: 100, status: "ACTIVE" },
  };
});

describe("thẻ tuyến đủ thông tin để giao (SHIP-1)", () => {
  it("mỗi điểm chưa xong có địa chỉ, chỉ đường, hàng, cân nặng, ghi chú và nút gọi người nhận", async () => {
    state.routes = [
      route({
        stops: [
          stop(1, { note: "Tầng 5", recipient_name: "Chị Lan", recipient_phone: "0912 345 678" }),
          stop(2, { status: "COMPLETED" }),
        ],
      }),
    ];
    await open();
    const items = document.querySelectorAll(".stop-info");
    expect(items).toHaveLength(1);
    const shown = items[0].textContent;
    for (const part of ["ORD000001", "Số 1 Lê Lợi", "Bánh ×2", "3 kg", "Tầng 5", "Chị Lan"])
      expect(shown).toContain(part);
    expect(items[0].querySelector('a[href="tel:0912345678"]')).toBeTruthy();
    expect(items[0].querySelector('a[href*="destination=10.79,106.69"]')).toBeTruthy();
  });

  it("không có người nhận riêng thì gọi người đặt; nội dung khách gõ không thành mã HTML", async () => {
    state.routes = [route({ stops: [stop(1, { note: "<img src=x>" })] })];
    await open();
    expect(document.querySelector('a[href="tel:0901234567"]').textContent).toContain("người đặt");
    expect(document.querySelector(".stop-info img")).toBeNull();
  });
});

describe("nghỉ và nhận đơn (SHIP-3, 6, 9)", () => {
  it("Tạm nghỉ báo máy chủ, tải lại vẫn là đang nghỉ và không hỏi vị trí", async () => {
    const { calls } = await open();
    button("Tạm nghỉ").click();
    await settle(20);
    expect(sent(calls, "POST", "/shippers/me/accepting")[0].body).toEqual({ accepting: false });
    expect(text()).toContain("Đang tạm nghỉ");
    await open();
    expect(text()).toContain("Đang tạm nghỉ");
    expect(geolocation.getCurrentPosition).not.toHaveBeenCalled();
    button("Nhận đơn lại").click();
    await settle(20);
    expect(state.accepting).toBe(true);
  });

  it("đã bật vị trí thì tải lại tự bật tiếp", async () => {
    await open();
    button("Bật vị trí").click();
    await settle(20);
    geolocation.getCurrentPosition.mockClear();
    await open();
    expect(geolocation.getCurrentPosition).toHaveBeenCalled();
    expect(button("Bật vị trí")).toBeUndefined();
  });

  it("vị trí chọn trên bản đồ vẫn được báo tiếp sau khi tải lại", async () => {
    localStorage.setItem("ext_wait_3", JSON.stringify({ lat: 10.78, lng: 106.7, name: "Chợ Bến Thành" }));
    const { calls, tick } = await open();
    expect(sent(calls, "POST", "/shippers/me/location")[0].body).toEqual({ lat: 10.78, lng: 106.7 });
    expect(text()).toContain("Đang chờ đơn ở gần Chợ Bến Thành");
    await tick(60000);
    expect(sent(calls, "POST", "/shippers/me/location").length).toBeGreaterThan(1);
    expect(geolocation.getCurrentPosition).not.toHaveBeenCalled();
  });

  it("chưa có xe: nói rõ lý do và cho khai xe ngay", async () => {
    state.vehicle = null;
    const { calls } = await open();
    expect(text()).toContain("Bạn chưa có xe");
    expect(button("Bật vị trí")).toBeUndefined();
    button("Khai xe của tôi").click();
    await settle(20);
    submitDialog({ plate_number: "59X1-9", vehicle_type: "VAN", capacity_kg: "150" });
    await settle(20);
    expect(sent(calls, "PUT", "/shippers/me/vehicle")[0].body).toEqual({
      plate_number: "59X1-9",
      vehicle_type: "VAN",
      capacity_kg: 150,
    });
  });

  it("bấm avatar sửa được họ tên và số điện thoại", async () => {
    const { calls } = await open({ "PUT /auth/me": (body) => ({ ...ME, ...body }) });
    document.getElementById("b-me").click();
    await settle(20);
    submitDialog({ full_name: "Tên Mới", phone: "0901234567" });
    await settle(20);
    expect(sent(calls, "PUT", "/auth/me")[0].body).toEqual({ full_name: "Tên Mới", phone: "0901234567" });
    expect(document.getElementById("who").textContent).toBe("Tên Mới");
  });

  it("hết tuyến mà vị trí đang tắt thì không còn ghi 'Đang chờ đơn'", async () => {
    const { tick } = await open();
    button("Bật vị trí").click();
    gps.ok.at(-1)(position(10.7769, 106.7009));
    await settle(20);
    expect(text()).toContain("Đang chờ đơn ở gần vị trí hiện tại");
    localStorage.clear();
    state.routes = [route({ status: "PLANNED" })];
    state.notes = [{ notification_id: 5, type: "ASSIGNMENT", title: "Tuyến mới" }];
    await tick(10000);
    state.routes = [];
    state.notes = [{ notification_id: 6, type: "ASSIGNMENT", title: "Tuyến đã bị hủy" }];
    await tick(10000);
    expect(button("Bật vị trí")).toBeTruthy();
    expect(text()).not.toContain("Đang chờ đơn ở gần");
  });
});

describe("đơn mới và giờ trả lời (SHIP-2, SHIP-10)", () => {
  it("đơn tới ngay sau khi mở trang vẫn hiện ở lần hỏi đầu", async () => {
    const { tick } = await open();
    expect(text()).toContain("Chưa có tuyến nào");
    state.routes = [route({ status: "PLANNED" })];
    state.notes = [{ notification_id: 9, type: "ASSIGNMENT", title: "Bạn được phân công tuyến mới" }];
    await tick(10000);
    expect(text()).toContain("Tuyến #1");
  });

  it("đếm ngược thời gian trả lời, hết giờ thì nói rõ", async () => {
    state.routes = [
      route({ status: "PLANNED", answer_left_s: 125, stops: [stop(1, { pickup_id: 4 })], pickups: [pickup(4)] }),
    ];
    await open();
    expect(document.querySelector(".answer-timer").textContent).toMatch(/2:0[45]/);
    state.routes[0].answer_left_s = 0;
    await open();
    expect(document.querySelector(".answer-timer").textContent).toContain("Đã quá giờ");
  });

  it("nhắc 'Đơn đang chờ bạn' hiện trên trang và rung máy", async () => {
    const { tick, navigator } = await open();
    state.notes = [{ notification_id: 4, type: "NO_ANSWER", title: "Đơn đang chờ bạn" }];
    await tick(10000);
    expect(toastText()).toBe("Đơn đang chờ bạn");
    expect(navigator.vibrate).toHaveBeenCalled();
  });
});

describe("số trên màn hình theo GPS (SHIP-5)", () => {
  it("mỗi lượt GPS đổi bốn ô số mà không vẽ lại cả trang", async () => {
    state.routes = [route({ live: live() })];
    let eta = 14.2;
    const { calls } = await open({
      "POST /routes/1/gps": () => ({
        arrived_stops: [],
        completed_stops: [],
        route: route({ live: live({ current_eta_min: eta, remaining_distance_km: 2.84 }) }),
      }),
    });
    expect(text()).toContain("22.8 phút");
    button("Bật GPS").click();
    await settle(20);
    gps.ok.at(-1)(position(10.78, 106.7, 1000000));
    await settle(30);
    expect(text()).toContain("14.2 phút");
    const listed = sent(calls, "GET", "/routes").length;
    eta = 2;
    gps.ok.at(-1)(position(10.79, 106.7, 1010000));
    await settle(30);
    expect(text()).toContain("2 phút");
    expect(text()).not.toContain("14.2 phút");
    expect(sent(calls, "GET", "/routes")).toHaveLength(listed);
  });
});

describe("nút chính đúng việc (SHIP-8)", () => {
  it("đang đứng ở điểm giao thì nút chính là giao đơn đó, dù còn đơn khác chưa lấy", async () => {
    state.routes = [
      route({ stops: [stop(1, { arrived_at: "x" }), stop(2, { pickup_id: 4 })], pickups: [pickup(4)], live: live() }),
    ];
    await open();
    expect(primary().textContent).toBe("Đã giao ORD000001");
    expect(button("Đã lấy hàng").textContent).toContain("ORD000002");
  });

  it("chưa tới đâu thì theo thứ tự điểm: việc đứng trước là nút chính", async () => {
    state.routes = [route({ stops: [stop(1), stop(2, { pickup_id: 4 })], pickups: [pickup(4)] })];
    await open();
    expect(primary().textContent).toContain("Đã giao ORD000001");
    state.routes = [route({ stops: [stop(1, { pickup_id: 4 }), stop(2)], pickups: [pickup(4)] })];
    await open();
    expect(primary().textContent).toBe("Đã lấy hàng ORD000001");
  });

  it("lấy hàng khi còn ở xa thì hỏi lại, ở gần thì không", async () => {
    const stops = [stop(1, { pickup_id: 4 })];
    state.routes = [route({ stops, pickups: [pickup(4)], live: live({ last_location: { lat: 10.82, lng: 106.7 } }) })];
    let { calls, confirm } = await open();
    confirm.mockReturnValue(false);
    primary().click();
    await settle(20);
    expect(confirm.mock.calls[0][0]).toContain("4,8 km");
    expect(sent(calls, "POST", "/routes/1/pickups/4/confirm")).toHaveLength(0);
    state.routes[0].live = live();
    ({ calls, confirm } = await open());
    primary().click();
    await settle(20);
    expect(confirm).not.toHaveBeenCalled();
    expect(sent(calls, "POST", "/routes/1/pickups/4/confirm")).toHaveLength(1);
  });
});

describe("sự cố và mã nhận hàng (SHIP-11, 12, 13)", () => {
  it("đã báo xe hỏng thì thẻ nói rõ đang chờ quản lý và không còn nút chính", async () => {
    state.routes = [route()];
    state.exceptions = [{ exception_id: 1, route_id: 1, category: "VEHICLE_BREAKDOWN", status: "OPEN" }];
    await open();
    expect(text()).toContain("Đã báo: Xe hỏng. Đang chờ quản lý xử lý");
    expect(primary()).toBeNull();
    expect(button("Đã giao ORD000001")).toBeTruthy();
  });

  it("xe hỏng trước khi chạy thì không còn nút Bắt đầu giao", async () => {
    state.routes = [route({ status: "PLANNED" })];
    state.exceptions = [{ exception_id: 1, route_id: 1, category: "VEHICLE_BREAKDOWN", status: "OPEN" }];
    await open();
    expect(button("Bắt đầu giao")).toBeUndefined();
  });

  it("bấm đúp Bắt đầu giao chỉ gửi một lần", async () => {
    state.routes = [route({ status: "PLANNED" })];
    const { calls } = await open({ "POST /routes/1/start": () => settle(10).then(() => ({ ok: true })) });
    button("Bắt đầu giao").click();
    button("Bắt đầu giao").click();
    await settle(40);
    expect(sent(calls, "POST", "/routes/1/start")).toHaveLength(1);
  });

  it("bắt đầu giao thì tự bật GPS; bị từ chối quyền thì tuyến vẫn chạy", async () => {
    state.routes = [route({ status: "PLANNED" })];
    const start = () => {
      state.routes = [route()];
      return { ok: true };
    };
    await open({ "POST /routes/1/start": start });
    button("Bắt đầu giao").click();
    await settle(40);
    expect(geolocation.watchPosition).toHaveBeenCalledTimes(1);
    expect(button("Tắt GPS")).toBeDefined();
    geolocation.watchPosition.mock.calls[0][1]({ code: 1 });
    await settle(20);
    expect(button("Bật GPS")).toBeDefined();
    expect(text()).toContain("ORD000001");
  });

  it("bấm chuông thì cuộn tới hộp thông báo", async () => {
    await open();
    const box = document.getElementById("notif-box");
    box.scrollIntoView = vi.fn();
    document.getElementById("b-bell").click();
    expect(box.scrollIntoView).toHaveBeenCalledTimes(1);
    document.getElementById("b-bell").click();
    expect(box.scrollIntoView).toHaveBeenCalledTimes(1);
  });

  it("ETA đang được tính lại thì không hiện số cũ", async () => {
    const live = { eta_stale: true, last_timestamp: "2026-12-23T01:00:00Z", current_eta_min: 9.4, stop_etas: [] };
    state.routes = [route({ live })];
    await open();
    expect(text()).toContain("ETA đang được tính lại");
    expect(text()).not.toContain("9.4 phút");
  });

  it("tuyến chưa chạy không báo ETA đang được tính lại", async () => {
    state.routes = [
      route({ status: "PLANNED", live: live({ eta_stale: true, last_timestamp: null, current_eta_min: null }) }),
    ];
    await open();
    expect(text()).not.toContain("ETA đang được tính lại");
  });

  it("theo chế độ tối đã chọn ở bảng điều khiển", async () => {
    localStorage.setItem("logistics-theme-v2", "dark");
    await open();
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    document.documentElement.classList.remove("dark");
  });

  it("hộp nhập mã ghi rõ đơn; sai mã hoặc mất mạng thì hộp mở lại, giữ số đã gõ", async () => {
    state.routes = [route({ stops: [stop(1, { arrived_at: "x", needs_code: true })] })];
    const answers = [
      () => {
        throw { status: 422, detail: "Mã nhận hàng không đúng, hãy hỏi lại khách" };
      },
      () => {
        throw new Error("rớt mạng");
      },
      () => ({}),
    ];
    const { calls } = await open({ "POST /routes/1/orders/1/deliver": () => answers.shift()() });
    primary().click();
    await settle(20);
    expect(document.querySelector("dialog[open] h3").textContent).toContain("ORD000001");
    await submitDialog({ code: "1111" });
    expect(document.querySelector("dialog[open]").textContent).toContain("Mã nhận hàng không đúng");
    await submitDialog({ code: "2222" });
    expect(document.querySelector("dialog[open]").textContent).toContain("Không kết nối được máy chủ");
    expect(document.querySelector('dialog[open] [name="code"]').value).toBe("2222");
    await submitDialog();
    expect(document.querySelector("dialog[open]")).toBeNull();
    expect(sent(calls, "POST", "/routes/1/orders/1/deliver").map((c) => c.body.code)).toEqual(["1111", "2222", "2222"]);
  });
});
