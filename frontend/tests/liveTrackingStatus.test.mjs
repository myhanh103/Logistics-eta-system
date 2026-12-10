import test from "node:test";
import assert from "node:assert/strict";
import { createStatusPoller, parseGpsTime, stopState, trackingDisplay } from "../src/lib/liveTrackingStatus.mjs";

const gpsTime = Date.parse("2026-12-10T08:00:00Z");
const trip = {
  status: "IN_TRANSIT", last_timestamp: "2026-12-10T08:00:00Z", updated_eta_min: 18,
  remaining_stops: ["A", "B"], delay_risk: "on_time",
};

test("GPS timestamp không offset được hiểu theo giờ Việt Nam như backend", () => {
  assert.equal(parseGpsTime("2026-12-10T15:00:00"), gpsTime);
  assert.equal(parseGpsTime("2026-12-10T15:00:00+07:00"), gpsTime);
  assert.ok(Number.isNaN(parseGpsTime(null)));
  assert.ok(Number.isNaN(parseGpsTime("không hợp lệ")));
});

test("GPS mới/cũ và ETA tính theo timestamp GPS, không cộng lại thời gian mỗi lần polling", () => {
  const fresh = trackingDisplay(trip, gpsTime + 60_000);
  const stale = trackingDisplay(trip, gpsTime + 61_000);
  assert.equal(fresh.gpsState, "fresh");
  assert.equal(stale.gpsState, "stale");
  assert.equal(stale.ageSeconds, 61);
  assert.equal(fresh.arrival, gpsTime + 18 * 60_000);
  assert.equal(fresh.arrival, stale.arrival);
});

test("chưa nhận GPS, chuyến chưa đi hoặc đã hoàn thành không có giờ đến giả", () => {
  assert.equal(trackingDisplay({ ...trip, last_timestamp: null }).gpsState, "missing");
  assert.equal(trackingDisplay({ ...trip, last_timestamp: null }).arrival, null);
  assert.equal(trackingDisplay({ ...trip, status: "PLANNED" }).arrival, null);
  assert.equal(trackingDisplay({ ...trip, status: "COMPLETED", remaining_stops: [] }).arrival, null);
  assert.equal(trackingDisplay({ ...trip, updated_eta_min: -1 }).arrival, null);
  assert.equal(trackingDisplay({ ...trip, updated_eta_min: null }).arrival, null);
});

test("giờ mô phỏng đi trước giờ thật không bị nhận là GPS mới; có thể phát hiện mô phỏng ngừng cập nhật", () => {
  assert.equal(trackingDisplay(trip, gpsTime - 10_000).gpsState, "future");
  assert.equal(trackingDisplay(trip, gpsTime - 10_000, true, gpsTime - 11_000).gpsState, "simulated");
  assert.equal(trackingDisplay(trip, gpsTime - 10_000, true, gpsTime - 71_000).gpsState, "simulated_stale");
});

test("hiển thị đúng ba mức rủi ro do backend trả về và không tự suy đoán mức lạ", () => {
  for (const [risk, label] of [["on_time", "Đúng giờ"], ["at_risk", "Có nguy cơ trễ"], ["late", "Trễ"]]) {
    assert.equal(trackingDisplay({ ...trip, delay_risk: risk }).risk.label, label);
  }
  assert.equal(trackingDisplay({ ...trip, delay_risk: "unknown" }).risk, null);
});

test("trạng thái từng đơn hàng được phân biệt rõ", () => {
  assert.equal(stopState({ order_id: "A", status: "COMPLETED" }, "B").label, "Đã giao");
  assert.equal(stopState({ order_id: "B", status: "PENDING" }, "B").label, "Điểm tiếp theo");
  assert.equal(stopState({ order_id: "C", status: "PENDING" }, "B").label, "Chờ giao");
});

function deferred() {
  let resolve;
  const promise = new Promise((r) => { resolve = r; });
  return { promise, resolve };
}

test("polling và làm mới thủ công dùng chung request; sau GPS POST lấy snapshot mới", async () => {
  let calls = 0;
  const first = deferred();
  const received = [];
  const poller = createStatusPoller({
    request: () => ++calls === 1 ? first.promise : Promise.resolve("new"),
    onSuccess: (data) => received.push(data), onError: assert.fail,
  });
  try {
    const pending = poller.refresh();
    assert.equal(poller.refresh(), pending);
    const afterWrite = poller.refreshAfterWrite();
    await Promise.resolve();
    assert.equal(calls, 1);
    first.resolve("old");
    await afterWrite;
    assert.equal(calls, 2);
    assert.deepEqual(received, ["old", "new"]);
  } finally { poller.stop(); }
});

test("polling phân loại lỗi mạng rồi tự phục hồi khi API hoạt động", async () => {
  let calls = 0;
  const events = [];
  const recovered = deferred();
  const poller = createStatusPoller({
    request: async () => { if (++calls === 1) throw new TypeError("Failed to fetch"); return trip; },
    onSuccess: () => { events.push("connected"); recovered.resolve(); },
    onError: (_, kind) => events.push(kind), intervalMs: 5,
  });
  try {
    await poller.refresh();
    assert.deepEqual(events, ["offline"]);
    await recovered.promise;
    assert.deepEqual(events, ["offline", "connected"]);
  } finally { poller.stop(); }
});

test("timeout hủy fetch và hiển thị lỗi riêng; lỗi HTTP không bị gọi là mất mạng", async () => {
  let calls = 0;
  const kinds = [];
  const poller = createStatusPoller({
    request: (signal) => ++calls === 1 ? new Promise((_, reject) => {
      signal.addEventListener("abort", () => reject(signal.reason), { once: true });
    }) : Promise.reject(new Error("HTTP 404")),
    onSuccess: assert.fail, onError: (_, kind) => kinds.push(kind), timeoutMs: 5,
  });
  try {
    await poller.refresh();
    await poller.refresh();
    assert.deepEqual(kinds, ["timeout", "error"]);
  } finally { poller.stop(); }
});

test("đổi chuyến hoặc rời trang hủy request và bỏ qua phản hồi trễ", async () => {
  const first = deferred();
  let signal;
  const received = [];
  const poller = createStatusPoller({
    request: (s) => { signal = s; return first.promise; },
    onSuccess: (data) => received.push(data), onError: assert.fail,
  });
  const pending = poller.refresh();
  await Promise.resolve();
  poller.stop();
  assert.equal(signal.aborted, true);
  first.resolve(trip);
  await pending;
  await poller.refresh();
  assert.deepEqual(received, []);
});
