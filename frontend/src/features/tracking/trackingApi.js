import { apiRequest, extApiRequest, extWsUrl, getToken } from "@/shared/api";
export function ingestGps(payload) {
  return apiRequest("/gps/ingest", { method: "POST", body: JSON.stringify(payload) });
}
export function getTripStatus(tripId) {
  return apiRequest(`/trips/${encodeURIComponent(tripId)}/status`);
}
export function createTrip(payload) {
  return apiRequest("/trips", { method: "POST", body: JSON.stringify(payload) });
}
export function listTrips() {
  return apiRequest("/trips");
}
export function resetTrip(tripId) {
  return apiRequest(`/trips/${encodeURIComponent(tripId)}/reset`, { method: "POST" });
}
export function deliverTripStop(tripId, orderId) {
  return apiRequest(`/trips/${encodeURIComponent(tripId)}/stops/${encodeURIComponent(orderId)}/deliver`, {
    method: "POST",
  });
}
export function simulateTripRun(tripId, { jamAt, startAt } = {}) {
  const params = new URLSearchParams();
  if (jamAt != null) params.set("jam_at", jamAt);
  if (startAt) params.set("start_at", startAt);
  return extApiRequest(`/trips/${encodeURIComponent(tripId)}/simulate-run?${params}`);
}
export function listSimulationRoutes() {
  return extApiRequest("/simulation/routes");
}
export function deleteTrip(tripId) {
  return extApiRequest(`/trips/${encodeURIComponent(tripId)}`, { method: "DELETE" });
}
export function openTripStatusSocket(tripId) {
  return new WebSocket(extWsUrl(`/ws/trips/${encodeURIComponent(tripId)}`), ["bearer", getToken() || ""]);
}
