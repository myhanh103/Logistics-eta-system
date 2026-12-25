import { apiRequest } from "@/shared/api";
export function getTrafficSummary(filters = {}) {
  const query = new URLSearchParams();
  Object.entries(filters).forEach(([key, value]) => {
    if (value) query.set(key, value);
  });
  return apiRequest(`/traffic/summary${query.size ? `?${query}` : ""}`);
}
