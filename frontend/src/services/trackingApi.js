import { apiRequest } from "./api";
export function ingestGps(payload) {
  return apiRequest("/gps/ingest", { method: "POST", body: JSON.stringify(payload) });
}
export function getTripStatus(tripId, options = {}) {
  return apiRequest(`/trips/${encodeURIComponent(tripId)}/status`, options);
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
export function getTripReplay(tripId, stepM = 200) {
  return apiRequest(`/trips/${encodeURIComponent(tripId)}/replay?step_m=${stepM}`);
}
