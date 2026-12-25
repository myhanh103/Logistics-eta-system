import { extApiRequest } from "@/shared/api";

export const getKpi = (days) => extApiRequest(`/reports/kpi?days=${days}`);
export const getDelayCauses = (days) => extApiRequest(`/reports/delay-causes?days=${days}`);
