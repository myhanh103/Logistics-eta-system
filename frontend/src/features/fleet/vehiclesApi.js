import { extApiRequest } from "@/shared/api";

export function listVehicles(status) {
  return extApiRequest(`/vehicles${status ? `?status=${encodeURIComponent(status)}` : ""}`);
}

export function createVehicle(body) {
  return extApiRequest("/vehicles", { method: "POST", body: JSON.stringify(body) });
}

export function updateVehicle(vehicleId, body) {
  return extApiRequest(`/vehicles/${vehicleId}`, { method: "PUT", body: JSON.stringify(body) });
}

export function deleteVehicle(vehicleId) {
  return extApiRequest(`/vehicles/${vehicleId}`, { method: "DELETE" });
}

export function assignVehicle(vehicleId, shipperId) {
  return extApiRequest(`/vehicles/${vehicleId}/assign`, {
    method: "POST",
    body: JSON.stringify({ shipper_id: shipperId }),
  });
}

export function unassignVehicle(vehicleId) {
  return extApiRequest(`/vehicles/${vehicleId}/unassign`, { method: "POST" });
}

export function setVehicleDepot(vehicleId, depotId) {
  return extApiRequest(`/vehicles/${vehicleId}/depot`, { method: "PUT", body: JSON.stringify({ depot_id: depotId }) });
}
