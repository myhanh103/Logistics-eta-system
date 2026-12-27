import { DELIVERY_STATUS_COLORS } from "@/config/mapConfig";

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function resolveStopVisualStatus(stop, { nextStopId, delayRisk } = {}) {
  const raw = String(stop.status || "").toUpperCase();
  if (raw === "COMPLETED" || raw === "DELIVERED") {
    return "COMPLETED";
  }
  if (stop.late === true) {
    return "LATE";
  }
  if (nextStopId && stop.order_id === nextStopId) {
    const risk = String(delayRisk || "").toLowerCase();
    if (risk === "late") return "LATE";
    if (risk === "at_risk") return "AT_RISK";
    return "IN_PROGRESS";
  }
  return "PENDING";
}

export function buildDeliveryPopupHtml(stop, index, visualStatus) {
  const statusInfo = DELIVERY_STATUS_COLORS[visualStatus] || DELIVERY_STATUS_COLORS.PENDING;
  const seq = stop.sequence ?? index + 1;
  const etaText =
    stop.etaText ?? (stop.arrival_s != null ? `${(Number(stop.arrival_s) / 60).toFixed(1)} phút` : "Đang cập nhật");
  const deadlineText =
    stop.deadline ||
    (stop.deadline_s != null ? `${(Number(stop.deadline_s) / 60).toFixed(1)} phút từ lúc xuất phát` : "Không có");
  const lat = Number(stop.lat).toFixed(5);
  const lng = Number(stop.lng).toFixed(5);

  return `
    <div style="min-width:210px;font-family:Inter,system-ui,sans-serif;font-size:12px;line-height:1.45;color:#0f172a;">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px;">
        <strong style="font-size:13px;">#${escapeHtml(seq)} · ${escapeHtml(stop.order_id)}</strong>
        <span style="padding:2px 6px;border-radius:9999px;font-size:11px;font-weight:600;color:#fff;background:${statusInfo.color};">
          ${escapeHtml(statusInfo.label)}
        </span>
      </div>
      ${stop.customer_name ? `<div><b>Khách hàng:</b> ${escapeHtml(stop.customer_name)}</div>` : ""}
      ${stop.address ? `<div><b>Địa chỉ:</b> ${escapeHtml(stop.address)}</div>` : ""}
      <div><b>Tọa độ GPS:</b> ${lat}, ${lng}</div>
      <div><b>Thứ tự giao:</b> Điểm số ${escapeHtml(seq)}</div>
      <div><b>ETA dự kiến:</b> ${escapeHtml(etaText)}</div>
      <div><b>Deadline:</b> ${escapeHtml(deadlineText)}</div>
    </div>
  `;
}
