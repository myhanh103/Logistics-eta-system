// VRP đa xe (P3, audit 12/2026): phân nhiều đơn cho nhiều shipper rảnh cùng lúc (sweep quanh kho).
// Xem backend/logistics_ext/services/vrp.py và backend/README.md.
import { extApiRequest } from "./api";

export function planMultiVehicleRoutes({ orderIds, depot, shipperIds }) {
  return extApiRequest("/routes/multi-vehicle", {
    method: "POST",
    body: JSON.stringify({
      order_ids: orderIds,
      depot,
      ...(shipperIds && shipperIds.length ? { shipper_ids: shipperIds } : {}),
    }),
  });
}
