import { apiRequest } from "@/shared/api";

export function reversePlace(lat, lng) {
  const params = new URLSearchParams({ lat: String(lat), lng: String(lng) });
  return apiRequest(`/geocode/reverse?${params}`);
}
