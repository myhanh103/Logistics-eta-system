import { expect, test } from "vitest";
import { overlaySimulation } from "@/features/tracking/LiveTrackingPage";

const status = {
  trip_id: "T",
  stops: [
    { order_id: "A", status: "PENDING" },
    { order_id: "B", status: "PENDING" },
  ],
};
const frame = (o) => ({
  lat: 1,
  lng: 2,
  at: "2026-12-22T05:00:00Z",
  completed_stops: [],
  next_stop: "A",
  eta_next_min: 5,
  ...o,
});
const run = {
  stops: [{ order_id: "A" }, { order_id: "B" }],
  frames: [
    frame({}),
    frame({ completed_stops: ["A"], next_stop: "B", eta_next_min: 9, delay_risk: "late" }),
    frame({ completed_stops: ["A", "B"], next_stop: null }),
  ],
};

test("khung hình mô phỏng đè lên trạng thái, không sửa trạng thái thật", () => {
  const out = overlaySimulation(status, { run, index: 1 });
  expect(out).toMatchObject({ current_next_stop: "B", remaining_stops: ["B"], updated_eta_min: 9, delay_risk: "late" });
  expect(out.stops.map((s) => s.status)).toEqual(["COMPLETED", "PENDING"]);
  expect(out.planned_geometry.coordinates).toHaveLength(3);
  expect(status.stops[0].status).toBe("PENDING");
  expect(overlaySimulation(status, { run, index: 2 })).toMatchObject({ status: "COMPLETED", remaining_geometry: null });
  expect(overlaySimulation(status, null)).toBe(status);
});
