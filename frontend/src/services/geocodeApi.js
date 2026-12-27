import { apiRequest } from "./api";

// Tìm địa điểm trong TP.HCM (backend gọi Nominatim/OpenStreetMap)
export function searchPlaces(query, limit = 5) {
  const params = new URLSearchParams({ q: query, limit: String(limit) });
  return apiRequest(`/geocode/search?${params}`);
}

// Tên địa điểm tại tọa độ (khi bấm lên bản đồ)
export function reversePlace(lat, lng) {
  const params = new URLSearchParams({ lat: String(lat), lng: String(lng) });
  return apiRequest(`/geocode/reverse?${params}`);
}
