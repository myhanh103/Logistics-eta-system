// Nhân viên/quản trị duyệt shipper tự đăng ký (is_active = 0 cho tới khi được duyệt).
import { extApiRequest } from "./api";

export function listPendingShippers() {
  return extApiRequest("/shippers/pending");
}

export function approveShipper(shipperId) {
  return extApiRequest(`/shippers/${shipperId}/approve`, { method: "POST" });
}

export function rejectShipper(shipperId) {
  return extApiRequest(`/shippers/${shipperId}/reject`, { method: "POST" });
}
