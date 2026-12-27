// "Chọn tuyến theo biển báo" (P3, audit 12/2026): khu vực cấm/giới hạn theo loại xe — mô phỏng
// biển cấm tải thực tế (xem backend/README.md). CRUD, chỉ nhân viên/quản trị.
import { extApiRequest } from "./api";

export function listZones() {
  return extApiRequest("/restricted-zones");
}

export function createZone(body) {
  return extApiRequest("/restricted-zones", { method: "POST", body: JSON.stringify(body) });
}

export function updateZone(zoneId, body) {
  return extApiRequest(`/restricted-zones/${zoneId}`, { method: "PUT", body: JSON.stringify(body) });
}

export function deleteZone(zoneId) {
  return extApiRequest(`/restricted-zones/${zoneId}`, { method: "DELETE" });
}
