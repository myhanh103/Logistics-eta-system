// Đơn hàng (nhân viên/quản trị xem danh sách để phân tuyến). Chưa có trang quản lý đơn/khách
// hàng riêng trong frontend — hàm này chỉ phục vụ việc chọn đơn khi phân tuyến (đơn lẻ/VRP đa xe).
import { extApiRequest } from "./api";

export function listOrders(status) {
  return extApiRequest(`/orders${status ? `?status=${encodeURIComponent(status)}` : ""}`);
}
