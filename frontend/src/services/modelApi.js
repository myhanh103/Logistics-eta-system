import { apiRequest } from "./api";

// Báo cáo đánh giá model ETA (eta_model/models/route_eta_model.metrics.json)
export function getModelMetrics() {
  return apiRequest("/model/metrics");
}
