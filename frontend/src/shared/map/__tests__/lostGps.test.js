import { describe, expect, it } from "vitest";
import { lostGpsRoutes } from "../fleetView";

describe("lostGpsRoutes", () => {
  it("chỉ liệt kê tuyến backend đánh dấu mất GPS", () => {
    const routes = [
      { route_id: 1, shipper_name: "Minh", gps_lost: true, gps_silent_min: 7.6 },
      { route_id: 2, shipper_name: "Lan", gps_lost: false, gps_silent_min: 0.4 },
      { route_id: 3, shipper_name: "Hùng", gps_lost: false, gps_silent_min: null },
    ];
    expect(lostGpsRoutes(routes)).toEqual(["Tuyến #1 (Minh): 8 phút"]);
    expect(lostGpsRoutes()).toEqual([]);
  });
});
