import { extApiRequest } from "@/shared/api";

export const listDepots = () => extApiRequest("/depots");
export const createDepot = (body) => extApiRequest("/depots", { method: "POST", body: JSON.stringify(body) });
export const deleteDepot = (depotId) => extApiRequest(`/depots/${depotId}`, { method: "DELETE" });
export const getCostRates = () => extApiRequest("/cost-rates");
export const setCostRate = (body) => extApiRequest("/cost-rates", { method: "PUT", body: JSON.stringify(body) });
