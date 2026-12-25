import { describe, expect, it } from "vitest";

import {
  categoryLabel,
  diffSequence,
  formatMinutes,
  formatTime,
  riskLabel,
  routeOptionLabel,
  shapeEtaHistory,
  suggestionStatusLabel,
} from "../dispatchData";

describe("diffSequence", () => {
  it("ghép thứ tự cũ/mới và đánh dấu điểm đổi vị trí", () => {
    const rows = diffSequence(["A", "B", "C"], ["A", "C", "B"]);
    expect(rows).toEqual([
      { orderCode: "A", from: 1, to: 1, moved: false },
      { orderCode: "C", from: 3, to: 2, moved: true },
      { orderCode: "B", from: 2, to: 3, moved: true },
    ]);
  });

  it("chịu được dữ liệu thiếu và điểm chỉ có ở một phía", () => {
    expect(diffSequence(null, undefined)).toEqual([]);
    expect(diffSequence(["A"], ["B"])).toEqual([{ orderCode: "B", from: null, to: 1, moved: true }]);
  });
});

describe("nhãn tiếng Việt", () => {
  it("categoryLabel/riskLabel/suggestionStatusLabel có nhãn và rơi về mã gốc", () => {
    expect(categoryLabel("VEHICLE_BREAKDOWN")).toBe("Xe hỏng");
    expect(categoryLabel("LẠ")).toBe("LẠ");
    expect(riskLabel("at_risk")).toBe("Có nguy cơ trễ");
    expect(riskLabel(null)).toBe("—");
    expect(suggestionStatusLabel("PENDING")).toBe("Chờ duyệt");
    expect(suggestionStatusLabel("APPROVED")).toBe("Đã duyệt");
  });

  it("routeOptionLabel gộp mã tuyến, shipper và trạng thái", () => {
    expect(routeOptionLabel({ route_id: 7, shipper_name: "An", status: "IN_PROGRESS" })).toBe(
      "Tuyến #7 · An · Đang giao",
    );
    expect(routeOptionLabel({ route_id: 8 })).toBe("Tuyến #8");
  });
});

describe("định dạng", () => {
  it("formatMinutes làm tròn 1 chữ số, thiếu thì gạch", () => {
    expect(formatMinutes(12.345)).toBe("12,3 phút");
    expect(formatMinutes(null)).toBe("—");
  });

  it("formatTime trả nguyên chuỗi khi không phân tích được", () => {
    expect(formatTime("")).toBe("—");
    expect(formatTime("không phải ngày")).toBe("không phải ngày");
    expect(formatTime("2026-12-19T08:05:00+07:00")).toMatch(/2026/);
  });
});

describe("shapeEtaHistory", () => {
  it("sắp theo thời điểm ghi, dựng nhãn rủi ro và giữ mã đơn", () => {
    const rows = shapeEtaHistory([
      {
        eta_id: 2,
        order_code: "B",
        eta_min: 9,
        remaining_km: 1.234,
        delay_risk: "late",
        recorded_at: "2026-12-19T09:00:00",
      },
      {
        eta_id: 1,
        order_code: "A",
        eta_min: null,
        remaining_km: null,
        delay_risk: "on_time",
        recorded_at: "2026-12-19T08:00:00",
      },
    ]);
    expect(rows.map((r) => r.id)).toEqual([1, 2]);
    expect(rows[0]).toMatchObject({ orderCode: "A", eta: "—", distance: "—", risk: "Đúng giờ" });
    expect(rows[1]).toMatchObject({ orderCode: "B", eta: "9,0 phút", distance: "1,23 km", risk: "Trễ" });
  });

  it("danh sách rỗng/null cho mảng rỗng", () => {
    expect(shapeEtaHistory(null)).toEqual([]);
  });
});
