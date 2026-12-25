import { describe, expect, it, vi } from "vitest";

import { apiRequest } from "@/shared/api";
import { deliverTripStop, openTripStatusSocket } from "../trackingApi";

vi.mock("@/shared/api", () => ({
  apiRequest: vi.fn(() => Promise.resolve({})),
  extApiRequest: vi.fn(),
  extWsUrl: (path) => `ws://may-chu${path}`,
  getToken: () => "tok.sig",
}));

describe("openTripStatusSocket", () => {
  it("gửi token trong subprotocol, không để lộ trên URL", () => {
    const Socket = vi.fn(function () {});
    vi.stubGlobal("WebSocket", Socket);
    openTripStatusSocket("RT 1");
    expect(Socket).toHaveBeenCalledWith("ws://may-chu/ws/trips/RT%201", ["bearer", "tok.sig"]);
    vi.unstubAllGlobals();
  });
});

describe("deliverTripStop", () => {
  it("POST xác nhận đã giao, mã chuyến và mã đơn được mã hoá trong URL", async () => {
    await deliverTripStop("TRIP 1", "ORD/01");
    expect(apiRequest).toHaveBeenCalledWith("/trips/TRIP%201/stops/ORD%2F01/deliver", { method: "POST" });
  });
});
