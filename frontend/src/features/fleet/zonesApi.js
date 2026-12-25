import { extApiRequest } from "@/shared/api";

export function listZones() {
  return extApiRequest("/restricted-zones");
}

export function createZone(body) {
  return extApiRequest("/restricted-zones", { method: "POST", body: JSON.stringify(body) });
}

export function deleteZone(zoneId) {
  return extApiRequest(`/restricted-zones/${zoneId}`, { method: "DELETE" });
}
