import { afterEach, expect, test, vi } from "vitest";
import { syncDriverMarker } from "../DriverMarker";

afterEach(() => vi.unstubAllGlobals());

test("vị trí mới tới trước khi trượt xong thì xe vẫn tiến, không kẹt ở chỗ cũ", () => {
  let now = 0;
  let step = null;
  vi.stubGlobal("requestAnimationFrame", (fn) => ((step = fn), 1));
  vi.stubGlobal("cancelAnimationFrame", () => (step = null));
  vi.spyOn(performance, "now").mockImplementation(() => now);
  let at = [106.7, 10.7];
  const marker = {
    setLngLat: (p) => ((at = p), marker),
    getLngLat: () => ({ toArray: () => at }),
    getElement: () => document.createElement("div"),
    getPopup: () => ({ setHTML: () => {}, setDOMContent: () => {} }),
    setPopup: () => marker,
  };
  const ref = { current: { marker, lngLat: at, animId: null } };
  for (let i = 1; i <= 20; i += 1) {
    syncDriverMarker({}, ref, { lat: 10.7 + i * 0.01, lng: 106.7 }, null);
    now += 120;
    step?.(now);
  }
  expect(at[1]).toBeGreaterThan(10.85);
});
