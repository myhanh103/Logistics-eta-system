import { extApiRequest } from "@/shared/api";

const SLOW = 120000;

export function proposeDispatch({ orderIds, depot, depotId, shipperIds }) {
  return extApiRequest("/dispatch-decisions", {
    method: "POST",
    timeoutMs: SLOW,
    body: JSON.stringify({
      order_ids: orderIds,
      ...(depot ? { depot } : {}),
      ...(depotId ? { depot_id: depotId } : {}),
      ...(shipperIds && shipperIds.length ? { shipper_ids: shipperIds } : {}),
    }),
  });
}

export const proposeRescue = (routeId) =>
  extApiRequest(`/routes/${routeId}/rescue`, { method: "POST", timeoutMs: SLOW });

export const listDispatchDecisions = () => extApiRequest("/dispatch-decisions?limit=10");

export const decideDispatch = (decisionId, approve) =>
  extApiRequest(`/dispatch-decisions/${decisionId}/${approve ? "approve" : "reject"}`, {
    method: "POST",
    timeoutMs: SLOW,
  });
