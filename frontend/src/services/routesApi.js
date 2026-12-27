import { apiRequest } from "./api";

// Adapter giữ nguyên format mà giao diện tuần 1–2 đang sử dụng.
export async function compareRoutes(payload) {
  const data = await apiRequest("/routes/compare", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  const routes = data.routes || data.candidate_routes || [];
  return {
    ...data,
    candidate_routes: routes.map((route) => ({
      ...route,
      predicted_duration_min: route.predicted_eta_min ?? route.predicted_duration_min ?? route.osrm_duration_min ?? 0,
      prediction_source: route.source ?? route.prediction_source ?? "UNKNOWN",
    })),
  };
}
