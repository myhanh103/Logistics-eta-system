import { apiRequest } from "@/shared/api";
export function optimizeMultiStop(payload) {
  return apiRequest("/routes/multistop", { method: "POST", body: JSON.stringify(payload), timeoutMs: 60000 });
}
