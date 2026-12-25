import { extApiRequest } from "@/shared/api";

export function dispatchOrder(orderId) {
  return extApiRequest(`/orders/${orderId}/dispatch`, { method: "POST" });
}

export function listOrders(status) {
  return extApiRequest(`/orders${status ? `?status=${encodeURIComponent(status)}` : ""}`);
}
