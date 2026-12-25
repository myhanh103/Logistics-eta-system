export const RISK_LABELS = { on_time: "Đúng hạn", at_risk: "Có nguy cơ trễ", late: "Dự báo trễ" };
export function formatArrival(lastTimestamp, etaMin) {
  const t = Date.parse(lastTimestamp);
  if (etaMin == null || Number.isNaN(t)) return null;
  return new Date(t + Number(etaMin) * 60000).toLocaleTimeString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Ho_Chi_Minh",
  });
}

export function etaLine(lastTimestamp, etaMin) {
  if (etaMin == null) return "Chưa có (chưa nhận GPS)";
  const at = formatArrival(lastTimestamp, etaMin);
  return `${etaMin} phút${at ? ` · dự kiến tới ${at}` : ""}`;
}

const DONE_TEXT = { COMPLETED: "Đã giao", FAILED: "Giao thất bại", CANCELLED: "Đã hủy" };

export function missingEtaText(live) {
  if (!live?.last_timestamp) return "Chưa có (tuyến chưa nhận GPS)";
  if (live.eta_stale) return "Đang tính lại (kế hoạch vừa đổi, chờ GPS kế tiếp)";
  return "Chưa có ETA cho điểm này";
}

export function buildFleetStops(routes = []) {
  return routes.flatMap((route) => {
    const live = route.live || {};
    const etaByCode = new Map((live.eta_stale ? [] : live.stop_etas || []).map((e) => [e.order_id, e]));
    const vehicle = route.vehicle_id || `Tuyến #${route.route_id}`;
    return (route.stops || []).map((s) => {
      const eta = s.status === "PENDING" ? etaByCode.get(s.order_code) : null;
      return {
        key: `${route.route_id}:${s.order_id}`,
        order_id: s.order_code,
        sequence: s.seq,
        lat: s.lat,
        lng: s.lng,
        status: s.status,
        address: s.delivery_address,
        ready_at: s.ready_at,
        deadline: s.deadline,
        vehicle,
        delay_risk: eta?.delay_risk ?? null,
        etaText:
          s.status !== "PENDING"
            ? DONE_TEXT[s.status] || s.status
            : eta
              ? etaLine(live.last_timestamp, eta.eta_min)
              : missingEtaText(live),
        distanceText: eta ? `${eta.distance_km} km` : null,
      };
    });
  });
}

export function lostGpsRoutes(routes = []) {
  return routes
    .filter((r) => r.gps_lost)
    .map((r) => `Tuyến #${r.route_id} (${r.shipper_name}): ${Math.round(r.gps_silent_min)} phút`);
}
