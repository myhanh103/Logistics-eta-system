// Thông báo thật từ backend mở rộng (trước đây header chỉ hiển thị 2 thông báo hardcode,
// không bao giờ gọi API này dù backend đã có sẵn — xem audit hệ thống 12/2026).
import { extApiRequest } from "./api";

export function listNotifications(unreadOnly = false) {
  return extApiRequest(`/notifications${unreadOnly ? "?unread_only=true" : ""}`);
}

export function markNotificationRead(notificationId) {
  return extApiRequest(`/notifications/${notificationId}/read`, { method: "POST" });
}

export function markAllNotificationsRead() {
  return extApiRequest("/notifications/read-all", { method: "POST" });
}

// "Vừa xong" / "15 phút trước" / "3 giờ trước" / "2 ngày trước" từ created_at (ISO, UTC).
export function relativeTime(iso) {
  const diffMs = Date.now() - new Date(iso).getTime();
  const minutes = Math.floor(diffMs / 60_000);
  if (minutes < 1) return "Vừa xong";
  if (minutes < 60) return `${minutes} phút trước`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} giờ trước`;
  return `${Math.floor(hours / 24)} ngày trước`;
}
