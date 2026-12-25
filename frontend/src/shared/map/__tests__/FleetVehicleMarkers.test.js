import { describe, expect, it, vi } from "vitest";
import { buildFleetRouteFeatures, syncFleetVehicleMarkers } from "../FleetVehicleMarkers";
import { buildFleetStops, formatArrival } from "../fleetView";
import { syncDeliveryMarkers } from "../DeliveryMarkers";
import { resolveStopVisualStatus } from "../DeliveryPopup";
import { clusterPoints } from "../markerClustering";

vi.mock("maplibre-gl", () => {
  class FakeMarker {
    constructor(opts = {}) {
      this._lngLat = null;
      this._el = opts.element || document.createElement("div");
      this.removed = false;
      FakeMarker.created += 1;
    }
    setLngLat(lngLat) {
      this._lngLat = lngLat;
      return this;
    }
    setPopup(p) {
      this._popup = p;
      return this;
    }
    addTo() {
      return this;
    }
    getElement() {
      return this._el;
    }
    remove() {
      this.removed = true;
    }
  }
  FakeMarker.created = 0;
  class FakePopup {
    setHTML(html) {
      this.html = html;
      this.setCount = (this.setCount || 0) + 1;
      return this;
    }
  }
  return { Marker: FakeMarker, Popup: FakePopup };
});

const fakeMap = {};

const movingRoute = (lat, eta = 5) => ({
  route_id: 1,
  vehicle_id: "TRUCK_01",
  status: "IN_PROGRESS",
  stops: [{ seq: 1, status: "PENDING", order_code: "DH1" }],
  live: {
    last_location: { lat, lng: 106.7 },
    last_timestamp: "2026-12-18T03:00:00Z",
    delay_risk: "on_time",
    current_eta_min: eta,
  },
});

describe("syncFleetVehicleMarkers", () => {
  it("chỉ vẽ marker cho xe đã có GPS; chuyến chưa nhận GPS (vị trí = kho đặt sẵn) không vẽ", () => {
    const registry = new Map();
    const routes = [
      movingRoute(10.77),
      { route_id: 2, vehicle_id: "TRUCK_02", status: "PLANNED", live: null },
      { route_id: 3, status: "PLANNED", live: { last_location: { lat: 10.77, lng: 106.7 }, last_timestamp: null } },
    ];
    const result = syncFleetVehicleMarkers(fakeMap, registry, routes);
    expect(registry.size).toBe(1);
    expect(result).toHaveLength(1);
    expect(result[0].route.vehicle_id).toBe("TRUCK_01");
  });

  it("GPS mới chỉ dời marker cũ (không tạo lại), popup chỉ cập nhật khi nội dung đổi", () => {
    const registry = new Map();
    syncFleetVehicleMarkers(fakeMap, registry, [movingRoute(10.77)]);
    const entry = registry.get(1);
    syncFleetVehicleMarkers(fakeMap, registry, [movingRoute(10.78)]);
    expect(registry.get(1).marker).toBe(entry.marker);
    expect(entry.marker._lngLat).toEqual([106.7, 10.78]);
    expect(entry.popup.setCount).toBe(1);
    syncFleetVehicleMarkers(fakeMap, registry, [movingRoute(10.79, 9)]);
    expect(entry.popup.setCount).toBe(2);
    expect(entry.popup.html).toContain("9 phút");
  });

  it("gỡ marker của tuyến không còn trong danh sách", () => {
    const registry = new Map();
    syncFleetVehicleMarkers(fakeMap, registry, [movingRoute(10.77)]);
    const marker = registry.get(1).marker;
    syncFleetVehicleMarkers(fakeMap, registry, []);
    expect(marker.removed).toBe(true);
    expect(registry.size).toBe(0);
  });

  it("trả về mảng rỗng và không throw khi không có map", () => {
    expect(syncFleetVehicleMarkers(null, new Map(), [{ route_id: 1 }])).toEqual([]);
  });
});

describe("buildFleetRouteFeatures", () => {
  it("vẽ đường phác thảo kho -> các điểm giao theo thứ tự khi chưa có đường còn lại từ OSRM", () => {
    const routes = [
      {
        route_id: 1,
        status: "IN_PROGRESS",
        depot_lat: 10.77,
        depot_lng: 106.7,
        stops: [{ lat: 10.78, lng: 106.71 }],
        live: { delay_risk: "on_time" },
      },
    ];
    const planned = buildFleetRouteFeatures(routes).find((f) => f.properties.route_id === "planned-1");
    expect(planned.geometry.coordinates).toEqual([
      [106.7, 10.77],
      [106.71, 10.78],
    ]);
    expect(planned.properties.dashed).toBe(true);
  });

  it("ưu tiên đường còn lại theo đường bộ (remaining_geometry) thay cho đường phác thảo", () => {
    const routes = [
      {
        route_id: 4,
        status: "IN_PROGRESS",
        depot_lat: 10.77,
        depot_lng: 106.7,
        stops: [{ lat: 10.78, lng: 106.71 }],
        live: {
          remaining_geometry: {
            type: "LineString",
            coordinates: [
              [106.7, 10.77],
              [106.705, 10.775],
              [106.71, 10.78],
            ],
          },
        },
      },
    ];
    const ids = buildFleetRouteFeatures(routes).map((f) => f.properties.route_id);
    expect(ids).toEqual(["remaining-4"]);
  });

  it("vẽ quỹ đạo thực tế (trail) khi có từ 2 điểm GPS đã ghi nhận trở lên", () => {
    const routes = [
      {
        route_id: 2,
        status: "IN_PROGRESS",
        stops: [],
        live: {
          delay_risk: "on_time",
          trail: [
            { lat: 10.77, lng: 106.7 },
            { lat: 10.78, lng: 106.71 },
          ],
        },
      },
    ];
    const trail = buildFleetRouteFeatures(routes).find((f) => f.properties.route_id === "trail-2");
    expect(trail.geometry.coordinates).toEqual([
      [106.7, 10.77],
      [106.71, 10.78],
    ]);
    expect(trail.properties.dashed).toBe(false);
  });

  it("không vẽ đường nào khi tuyến không đủ toạ độ hợp lệ", () => {
    expect(buildFleetRouteFeatures([{ route_id: 3, status: "PLANNED", stops: [], live: {} }])).toEqual([]);
  });
});

describe("buildFleetStops", () => {
  const route = {
    route_id: 7,
    vehicle_id: "VH7",
    stops: [
      { order_id: 11, order_code: "DH11", seq: 1, status: "COMPLETED", lat: 10.77, lng: 106.7 },
      { order_id: 12, order_code: "DH12", seq: 2, status: "PENDING", lat: 10.78, lng: 106.7, deadline: "x" },
      { order_id: 13, order_code: "DH13", seq: 3, status: "PENDING", lat: 10.79, lng: 106.7 },
    ],
    live: {
      last_timestamp: "2026-12-18T03:00:00Z",
      stop_etas: [
        { order_id: "DH12", eta_min: 12, distance_km: 2.5, delay_risk: "at_risk" },
        { order_id: "DH13", eta_min: 30, distance_km: 5.1, delay_risk: "late" },
      ],
    },
  };

  it("lấy số thứ tự thật trong tuyến và ETA riêng từng điểm do backend tính", () => {
    const [done, next, last] = buildFleetStops([route]);
    expect([done.sequence, next.sequence, last.sequence]).toEqual([1, 2, 3]);
    expect(done.etaText).toBe("Đã giao");
    expect(next.etaText).toBe("12 phút · dự kiến tới 10:12");
    expect(next.distanceText).toBe("2.5 km");
    expect(last.delay_risk).toBe("late");
    expect(next.key).toBe("7:12");
  });

  it("tuyến chưa nhận GPS: không tự suy ra ETA", () => {
    const [, next] = buildFleetStops([{ ...route, live: null }]);
    expect(next.etaText).toBe("Chưa có (tuyến chưa nhận GPS)");
    expect(next.distanceText).toBeNull();
    expect(next.delay_risk).toBeNull();
  });

  it("kế hoạch vừa đổi (eta_stale): không dùng ETA cũ, nói rõ đang tính lại", () => {
    const [, next] = buildFleetStops([{ ...route, live: { ...route.live, eta_stale: true } }]);
    expect(next.etaText).toBe("Đang tính lại (kế hoạch vừa đổi, chờ GPS kế tiếp)");
    expect(next.delay_risk).toBeNull();
  });

  it("điểm thất bại/hủy hiện đúng trạng thái và màu riêng, không lẫn với 'chưa thực hiện'", () => {
    const failed = { ...route, stops: [{ ...route.stops[1], status: "FAILED" }] };
    const [stop] = buildFleetStops([failed]);
    expect(stop.etaText).toBe("Giao thất bại");
    expect(resolveStopVisualStatus(stop)).toBe("FAILED");
  });

  it("giờ tới dự kiến neo theo thời điểm GPS dùng để tính ETA", () => {
    expect(formatArrival("2026-12-18T03:00:00Z", 75)).toBe("11:15");
    expect(formatArrival(null, 5)).toBeNull();
  });
});

describe("syncDeliveryMarkers", () => {
  it("cập nhật marker điểm giao tại chỗ theo key, gỡ điểm không còn", () => {
    const registry = new Map();
    const stops = [
      { key: "a", order_id: "A", lat: 10.77, lng: 106.7, status: "PENDING" },
      { key: "b", order_id: "B", lat: 10.78, lng: 106.7, status: "PENDING" },
    ];
    const first = syncDeliveryMarkers(fakeMap, registry, stops);
    expect(first).toHaveLength(2);
    const markerA = registry.get("stop:a").marker;
    syncDeliveryMarkers(fakeMap, registry, [{ ...stops[0], delay_risk: "late" }]);
    expect(registry.get("stop:a").marker).toBe(markerA);
    expect(registry.get("stop:a").el.style.backgroundColor).not.toBe("");
    expect(registry.has("stop:b")).toBe(false);
  });
});

describe("clusterPoints", () => {
  it("gom các điểm cùng ô trên màn hình, tách điểm ở xa", () => {
    const project = ([lng, lat]) => ({ x: lng, y: lat });
    const groups = clusterPoints(
      [
        [1, 1],
        [10, 10],
        [200, 200],
      ],
      project,
      48,
    );
    expect(groups.map((g) => g.members)).toEqual([[0, 1], [2]]);
    expect(groups[0].lngLat).toEqual([5.5, 5.5]);
  });
});

describe("icon trên bản đồ", () => {
  it("xe hiện đúng icon theo loại phương tiện, không còn chữ XE", () => {
    const registry = new Map();
    const types = ["MOTORBIKE", "VAN", "TRUCK"];
    syncFleetVehicleMarkers(
      fakeMap,
      registry,
      types.map((vehicle_type, i) => ({ ...movingRoute(10.7 + i / 100), route_id: i, vehicle_type })),
    );
    const els = types.map((_, i) => registry.get(i).marker.getElement());
    expect(els.map((el) => el.title)).toEqual(["Xe máy", "Xe tải nhỏ", "Xe tải"]);
    expect(new Set(els.map((el) => el.querySelector("svg").innerHTML)).size).toBe(3);
    expect(els.map((el) => el.textContent)).toEqual(["", "", ""]);
  });

  it("điểm giao là icon; bản đồ nhiều xe không có số, bản đồ một chuyến có số thứ tự nhỏ", () => {
    const face = (stop) => {
      const registry = new Map();
      syncDeliveryMarkers(fakeMap, registry, [{ order_id: "A", lat: 10.7, lng: 106.7, sequence: 3, ...stop }]);
      return [...registry.values()][0].el;
    };
    expect(face({ status: "PENDING", vehicle: "59C-1" }).textContent).toBe("");
    expect(face({ status: "PENDING", vehicle: "59C-1" }).querySelector("svg")).toBeTruthy();
    expect(face({ status: "PENDING" }).textContent).toBe("3");
  });
});
