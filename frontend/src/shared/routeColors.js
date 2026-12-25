import { PALETTE } from "./palette";

const RECOMMENDED_COLOR = PALETTE.primary;
const ALTERNATIVE_COLORS = [PALETTE.neutral, PALETTE.historical];

export function routeColor(routeId, routes, recommendedRouteId) {
  if (routeId === recommendedRouteId) return RECOMMENDED_COLOR;
  const alternatives = routes.filter((r) => r.route_id !== recommendedRouteId);
  const index = alternatives.findIndex((r) => r.route_id === routeId);
  return ALTERNATIVE_COLORS[Math.max(index, 0) % ALTERNATIVE_COLORS.length];
}
