// Màu cố định cho từng tuyến, dùng chung cho bản đồ, thẻ tuyến và chú thích.
// Tuyến đề xuất luôn xanh đậm; tuyến thay thế lần lượt cam, tím, xanh ngọc.
export const RECOMMENDED_COLOR = "#1d4ed8";
const ALTERNATIVE_COLORS = ["#f97316", "#9333ea", "#0d9488", "#db2777"];

export function routeColor(routeId, routes, recommendedRouteId) {
  if (routeId === recommendedRouteId) return RECOMMENDED_COLOR;
  const alternatives = routes.filter((r) => r.route_id !== recommendedRouteId);
  const index = alternatives.findIndex((r) => r.route_id === routeId);
  return ALTERNATIVE_COLORS[Math.max(index, 0) % ALTERNATIVE_COLORS.length];
}
