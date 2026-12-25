import { describe, expect, it, vi } from "vitest";
import { resolveVehicleStatus, isValidLatLng } from "../mapConfig";

describe("resolveVehicleStatus", () => {
  it("trả về DELAYED khi delay_risk là at_risk hoặc late, bất kể trạng thái GPS", () => {
    expect(resolveVehicleStatus({ status: "IN_PROGRESS", live: { delay_risk: "at_risk" } })).toBe("DELAYED");
    expect(resolveVehicleStatus({ status: "IN_PROGRESS", live: { delay_risk: "late" } })).toBe("DELAYED");
  });

  it("trả về PENDING khi tuyến chưa bắt đầu (PLANNED) và không có rủi ro trễ", () => {
    expect(resolveVehicleStatus({ status: "PLANNED", live: { delay_risk: "on_time" } })).toBe("PENDING");
  });

  it("trả về MOVING khi có vị trí GPS gần đây và không trễ", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-18T10:00:00Z"));
    const route = {
      status: "IN_PROGRESS",
      live: {
        delay_risk: "on_time",
        last_location: { lat: 10.77, lng: 106.7 },
        last_timestamp: "2026-12-18T09:58:00Z",
      },
    };
    expect(resolveVehicleStatus(route)).toBe("MOVING");
    vi.useRealTimers();
  });

  it("trả về IDLE khi tín hiệu GPS đã cũ quá 15 phút", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-18T10:00:00Z"));
    const route = {
      status: "IN_PROGRESS",
      live: {
        delay_risk: "on_time",
        last_location: { lat: 10.77, lng: 106.7 },
        last_timestamp: "2026-12-18T09:40:00Z",
      },
    };
    expect(resolveVehicleStatus(route)).toBe("IDLE");
    vi.useRealTimers();
  });

  it("trả về IDLE khi chưa từng có vị trí GPS nào", () => {
    expect(resolveVehicleStatus({ status: "IN_PROGRESS", live: { delay_risk: "on_time" } })).toBe("IDLE");
  });
});

describe("isValidLatLng", () => {
  it("chấp nhận toạ độ hợp lệ trong phạm vi Việt Nam", () => {
    expect(isValidLatLng(10.7769, 106.7009)).toBe(true);
  });

  it("từ chối toạ độ ngoài phạm vi hoặc không phải số", () => {
    expect(isValidLatLng(999, 106.7)).toBe(false);
    expect(isValidLatLng(NaN, 106.7)).toBe(false);
    expect(isValidLatLng("10.77", 106.7)).toBe(false);
  });
});
