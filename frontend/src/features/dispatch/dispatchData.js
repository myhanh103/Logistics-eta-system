const CATEGORY_LABELS = {
  VEHICLE_BREAKDOWN: "Xe hỏng",
  GPS_LOST: "Mất tín hiệu GPS",
  WRONG_ADDRESS: "Sai địa chỉ giao",
  CUSTOMER_UNAVAILABLE: "Khách không có nhà",
  CAPACITY_VIOLATION: "Vượt tải trọng",
  MISSED_WINDOW: "Lỡ khung giờ giao",
  OTHER: "Khác",
};
const RISK_LABELS = { on_time: "Đúng giờ", at_risk: "Có nguy cơ trễ", late: "Trễ" };
const SUGGESTION_STATUS = { PENDING: "Chờ duyệt", APPROVED: "Đã duyệt", REJECTED: "Đã từ chối" };
const ROUTE_STATUS = {
  PLANNED: "Đã lên kế hoạch",
  IN_PROGRESS: "Đang giao",
  COMPLETED: "Hoàn tất",
  CANCELLED: "Đã huỷ",
};

const AUDIT_ACTIONS = {
  USER_CREATED: "Tạo tài khoản",
  USER_LOCKED: "Khoá tài khoản",
  USER_UNLOCKED: "Mở khoá tài khoản",
  PASSWORD_CHANGED: "Tự đổi mật khẩu",
  PROFILE_UPDATED: "Tự sửa thông tin",
  PASSWORD_RESET: "Đặt lại mật khẩu",
  SHIPPER_APPROVED: "Duyệt shipper",
  SHIPPER_REJECTED: "Từ chối shipper",
  SHIPPER_UPDATED: "Sửa hồ sơ shipper",
  VEHICLE_CREATED: "Thêm xe",
  VEHICLE_UPDATED: "Sửa xe",
  VEHICLE_DELETED: "Xoá xe",
  VEHICLE_ASSIGNED: "Gán xe",
  VEHICLE_UNASSIGNED: "Gỡ xe",
  VEHICLE_DEPOT_SET: "Đổi kho của xe",
  VEHICLE_RESTORED: "Trả xe về hoạt động",
  DEPOT_CREATED: "Thêm kho",
  DEPOT_DELETED: "Xoá kho",
  COST_RATE_SET: "Nhập đơn giá",
  ZONE_CREATED: "Thêm khu vực cấm",
  ZONE_UPDATED: "Sửa khu vực cấm",
  ZONE_DELETED: "Xoá khu vực cấm",
  ORDER_CONFIRMED: "Xác nhận đơn",
  ORDER_UPDATED: "Sửa đơn",
  ORDER_CANCELLED: "Hủy đơn",
  ORDER_DECLINED: "Từ chối đơn",
  ORDER_NO_ANSWER: "Không trả lời đơn",
  ORDER_REDELIVER: "Cho giao lại",
  ORDER_ADDED_TO_ROUTE: "Thêm đơn vào tuyến",
  PICKUP_CONFIRMED: "Đã lấy hàng",
  ROUTE_CREATED: "Tạo tuyến",
  ROUTE_CANCELLED: "Hủy tuyến",
  DISPATCH_APPROVED: "Duyệt chia đơn",
  DISPATCH_REJECTED: "Bỏ đề xuất chia đơn",
  RESCUE_APPROVED: "Duyệt cứu đơn xe hỏng",
  REOPT_APPROVED: "Duyệt thứ tự giao mới",
  REOPT_REJECTED: "Bỏ thứ tự giao mới",
  SIMULATION_APPLIED: "Áp dụng phương án thử",
  EXCEPTION_REPORTED: "Báo sự cố",
  EXCEPTION_RESOLVED: "Xử lý xong sự cố",
};
export const AUDIT_ENTITIES = {
  user: "Tài khoản",
  order: "Đơn",
  route: "Tuyến",
  vehicle: "Xe",
  depot: "Kho",
  cost_rate: "Đơn giá",
  restricted_zone: "Khu vực cấm",
  exception: "Sự cố",
  dispatch_decision: "Đề xuất chia đơn",
  reopt_suggestion: "Đề xuất thứ tự giao",
};
export const auditActionLabel = (a) => AUDIT_ACTIONS[a] || a;
export const auditEntityLabel = (type, id) => `${AUDIT_ENTITIES[type] || type}${id == null ? "" : ` #${id}`}`;

export const categoryLabel = (c) => CATEGORY_LABELS[c] || c || "—";
export const riskLabel = (r) => RISK_LABELS[r] || r || "—";
export const suggestionStatusLabel = (s) => SUGGESTION_STATUS[s] || s || "—";

export function routeOptionLabel(route) {
  const parts = [`Tuyến #${route.route_id}`];
  if (route.shipper_name) parts.push(route.shipper_name);
  if (route.status) parts.push(ROUTE_STATUS[route.status] || route.status);
  return parts.join(" · ");
}

const num = (v, digits) => Number(v).toFixed(digits).replace(".", ",");

export function formatMinutes(v) {
  return v == null ? "—" : `${num(v, 1)} phút`;
}

export function formatTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString("vi-VN");
}

export function diffSequence(current, proposed) {
  const cur = current || [];
  return (proposed || []).map((code, i) => {
    const idx = cur.indexOf(code);
    return { orderCode: code, from: idx < 0 ? null : idx + 1, to: i + 1, moved: idx !== i };
  });
}

export function shapeEtaHistory(rows) {
  return [...(rows || [])]
    .sort((a, b) => String(a.recorded_at).localeCompare(String(b.recorded_at)) || a.eta_id - b.eta_id)
    .map((r) => ({
      id: r.eta_id,
      time: formatTime(r.recorded_at),
      orderCode: r.order_code || "—",
      eta: formatMinutes(r.eta_min),
      distance: r.remaining_km == null ? "—" : `${num(r.remaining_km, 2)} km`,
      risk: riskLabel(r.delay_risk),
      source: r.source || "—",
    }));
}
