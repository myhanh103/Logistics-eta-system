import { apiRequest } from "@/shared/api";

export function getModelMetrics() {
  return apiRequest("/model/metrics");
}
