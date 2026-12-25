import { extApiRequest } from "@/shared/api";

export const listRoutes = () => extApiRequest("/routes");

export const listReoptSuggestions = (routeId) => extApiRequest(`/routes/${routeId}/reopt-suggestions`);

export const decideReoptSuggestion = (routeId, suggestionId, approve) =>
  extApiRequest(`/routes/${routeId}/reopt-suggestions/${suggestionId}/${approve ? "approve" : "reject"}`, {
    method: "POST",
  });

export const listExceptions = (status = "OPEN") => extApiRequest(`/exceptions?status=${encodeURIComponent(status)}`);

export const resolveException = (exceptionId) =>
  extApiRequest(`/exceptions/${exceptionId}/resolve`, { method: "POST" });

export function listAuditLog(filters) {
  const given = Object.entries(filters).filter(([, value]) => value);
  return extApiRequest(`/audit-log?${new URLSearchParams(given)}`);
}

export const getEtaHistory = (routeId) => extApiRequest(`/routes/${routeId}/eta-history`);

export async function downloadRouteGpx(routeId) {
  const gpx = await extApiRequest(`/routes/${routeId}/gpx`, { asText: true });
  const url = URL.createObjectURL(new Blob([gpx], { type: "application/gpx+xml" }));
  const link = Object.assign(document.createElement("a"), { href: url, download: `route-${routeId}.gpx` });
  link.click();
  URL.revokeObjectURL(url);
}
