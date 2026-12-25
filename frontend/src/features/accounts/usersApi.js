import { extApiRequest } from "@/shared/api";

export const listUsers = () => extApiRequest("/users");
export const createUser = (body) => extApiRequest("/users", { method: "POST", body: JSON.stringify(body) });
export const resetPassword = (userId) => extApiRequest(`/users/${userId}/reset-password`, { method: "POST" });
export const setUserActive = (userId, active) =>
  extApiRequest(`/users/${userId}/${active ? "unlock" : "lock"}`, { method: "POST" });
