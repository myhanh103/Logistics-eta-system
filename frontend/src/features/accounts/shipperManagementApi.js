import { extApiRequest } from "@/shared/api";

export function listShippers(includeLocked = false) {
  return extApiRequest(`/shippers${includeLocked ? "?include_locked=true" : ""}`);
}

export function updateShipper(shipperId, body) {
  return extApiRequest(`/shippers/${shipperId}`, { method: "PUT", body: JSON.stringify(body) });
}

export function lockShipper(shipperId) {
  return extApiRequest(`/shippers/${shipperId}/lock`, { method: "POST" });
}

export function unlockShipper(shipperId) {
  return extApiRequest(`/shippers/${shipperId}/unlock`, { method: "POST" });
}

export function getShipperWorkload(shipperId) {
  return extApiRequest(`/shippers/${shipperId}/workload`);
}
