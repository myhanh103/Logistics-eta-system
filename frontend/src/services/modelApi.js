import { apiRequest } from "./api";

// Báo cáo đánh giá model ETA (ml/models/route_eta_model.metrics.json)
export function getModelMetrics() {
  return apiRequest("/model/metrics");
}
