import { describe, expect, it } from "vitest";
import uiReducer, { openTraffic, openTrip, setCollapsed, setPage, toggleCollapsed, toggleDark } from "../uiSlice";

describe("uiSlice", () => {
  it("initial state có page = 'home' và collapsed = false", () => {
    const state = uiReducer(undefined, { type: "@@INIT" });
    expect(state.page).toBe("home");
    expect(state.collapsed).toBe(false);
  });

  it("setPage đổi trang đang hiển thị", () => {
    const state = uiReducer(undefined, setPage("traffic"));
    expect(state.page).toBe("traffic");
  });

  it("toggleCollapsed đảo trạng thái sidebar", () => {
    const s1 = uiReducer(undefined, toggleCollapsed());
    expect(s1.collapsed).toBe(true);
    const s2 = uiReducer(s1, toggleCollapsed());
    expect(s2.collapsed).toBe(false);
  });

  it("setCollapsed đặt trạng thái sidebar theo giá trị truyền vào", () => {
    const state = uiReducer(undefined, setCollapsed(true));
    expect(state.collapsed).toBe(true);
  });

  it("toggleDark đảo chế độ tối/sáng", () => {
    const before = uiReducer(undefined, { type: "@@INIT" }).dark;
    const state = uiReducer(undefined, toggleDark());
    expect(state.dark).toBe(!before);
  });

  it("openTrip đặt openTripId và chuyển sang trang 'tracking'", () => {
    const state = uiReducer(undefined, openTrip("TRIP_123"));
    expect(state.openTripId).toBe("TRIP_123");
    expect(state.page).toBe("tracking");
  });

  it("openTraffic đặt trafficFilter (kèm mặc định route/slot='all') và chuyển sang trang 'traffic'", () => {
    const state = uiReducer(undefined, openTraffic({ route: "R2", slot: "cao_diem_chieu" }));
    expect(state.page).toBe("traffic");
    expect(state.trafficFilter.route).toBe("R2");
    expect(state.trafficFilter.slot).toBe("cao_diem_chieu");
    expect(state.trafficFilter.ts).toBeTypeOf("number");
  });

  it("openTraffic dùng giá trị mặc định 'all' khi không truyền route/slot", () => {
    const state = uiReducer(undefined, openTraffic());
    expect(state.trafficFilter.route).toBe("all");
    expect(state.trafficFilter.slot).toBe("all");
  });
});
