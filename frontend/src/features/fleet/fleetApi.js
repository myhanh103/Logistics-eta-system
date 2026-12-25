import { extApiRequest } from "@/shared/api";

export function getFleetMonitor() {
  return extApiRequest("/monitor");
}
