import { apiRequest } from "./api";
export function ingestGps(payload) {
  return apiRequest("/gps/ingest", { method: "POST", body: JSON.stringify(payload) });
}
export function getTripStatus(tripId) {
  return apiRequest(`/trips/${encodeURIComponent(tripId)}/status`);
}
