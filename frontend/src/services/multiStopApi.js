import { apiRequest } from "./api";
export function optimizeMultiStop(payload) {
  return apiRequest("/routes/multistop", { method: "POST", body: JSON.stringify(payload) });
}
