// Quản lý shipper đầy đủ (P1, audit 12/2026): khác shipperApprovalApi.js (chỉ duyệt/từ chối
// shipper tự đăng ký lần đầu) — đây là quản lý shipper ĐANG hoạt động: danh sách, sửa hồ sơ,
// khoá/mở khoá tài khoản, xem khối lượng công việc hiện tại.
import { extApiRequest } from "./api";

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
