import { apiRequest, extApiRequest, extWsUrl } from "./api";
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
export function getTripReplay(tripId, stepM = 200) {
  return apiRequest(`/trips/${encodeURIComponent(tripId)}/replay?step_m=${stepM}`);
}
// Xoá hẳn 1 chuyến (chỉ nhân viên/quản trị) — qua backend mở rộng để yêu cầu đăng nhập thật
// thay vì header X-API-Key tĩnh của hệ thống cũ.
export function deleteTrip(tripId) {
  return extApiRequest(`/trips/${encodeURIComponent(tripId)}`, { method: "DELETE" });
}
// URL WebSocket đẩy trạng thái chuyến realtime (thay cho poll 10s).
export function tripStatusWsUrl(tripId) {
  return extWsUrl(`/ws/trips/${encodeURIComponent(tripId)}`);
}
