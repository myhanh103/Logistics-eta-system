import { PALETTE } from "@/shared/palette";
import { DELIVERY_STATUS_COLORS } from "./mapConfig";
import { escapeHtml } from "@/shared/escapeHtml";

const RISK_TEXT = { on_time: "Đúng hạn", at_risk: "Có nguy cơ trễ", late: "Dự báo trễ" };

export function resolveStopVisualStatus(stop, { nextStopId, delayRisk } = {}) {
  const raw = String(stop.status || "").toUpperCase();
  if (raw === "COMPLETED" || raw === "DELIVERED") {
    return "COMPLETED";
  }
  if (raw === "FAILED" || raw === "CANCELLED") {
    return raw;
  }
  if (stop.late === true) {
    return "LATE";
  }
  const ownRisk = String(stop.delay_risk || "").toLowerCase();
  if (ownRisk === "late") return "LATE";
  if (ownRisk === "at_risk") return "AT_RISK";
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

  return `
    <div style="min-width:210px;font-family:Inter,system-ui,sans-serif;font-size:12px;line-height:1.45;color:${PALETTE.ink};">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px;">
        <strong style="font-size:13px;">#${escapeHtml(seq)} · ${escapeHtml(stop.order_id)}</strong>
        <span style="padding:2px 6px;border-radius:9999px;font-size:11px;font-weight:600;color:#fff;background:${statusInfo.color};">
          ${escapeHtml(statusInfo.label)}
        </span>
      </div>
      ${stop.customer_name ? `<div><b>Khách hàng:</b> ${escapeHtml(stop.customer_name)}</div>` : ""}
      ${stop.address ? `<div><b>Địa chỉ:</b> ${escapeHtml(stop.address)}</div>` : ""}
      <div><b>Thứ tự giao:</b> Điểm số ${escapeHtml(seq)}</div>
      ${stop.vehicle ? `<div><b>Xe:</b> ${escapeHtml(stop.vehicle)}</div>` : ""}
      <div><b>ETA dự kiến:</b> ${escapeHtml(etaText)}</div>
      ${stop.distanceText ? `<div><b>Quãng đường còn lại:</b> ${escapeHtml(stop.distanceText)}</div>` : ""}
      ${RISK_TEXT[stop.delay_risk] ? `<div><b>Rủi ro trễ:</b> ${escapeHtml(RISK_TEXT[stop.delay_risk])}</div>` : ""}
      ${stop.ready_at ? `<div><b>Khách nhận từ:</b> ${escapeHtml(new Date(stop.ready_at).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" }))}</div>` : ""}
      <div><b>Deadline:</b> ${escapeHtml(deadlineText)}</div>
    </div>
  `;
}
