import { extApiRequest } from "@/shared/api";

export function listPendingShippers() {
  return extApiRequest("/shippers/pending");
}

export function approveShipper(shipperId) {
  return extApiRequest(`/shippers/${shipperId}/approve`, { method: "POST" });
}

export function rejectShipper(shipperId) {
  return extApiRequest(`/shippers/${shipperId}/reject`, { method: "POST" });
}
