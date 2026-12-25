import { lazy } from "react";

export const AccountsPage = lazy(() => import("@/features/accounts/AccountsPage"));
export const HomeDashboardPage = lazy(() => import("@/features/home/HomeDashboardPage"));
export const RouteComparePage = lazy(() => import("@/features/routing/RouteComparePage"));
export const TrafficDashboard = lazy(() => import("@/features/traffic/TrafficDashboard"));
export const MultiStopPage = lazy(() => import("@/features/routing/MultiStopPage"));
export const LiveTrackingPage = lazy(() => import("@/features/tracking/LiveTrackingPage"));
export const ModelEvaluationPage = lazy(() => import("@/features/analytics/ModelEvaluationPage"));
export const ShipperApprovalPage = lazy(() => import("@/features/accounts/ShipperApprovalPage"));
export const ShipperManagementPage = lazy(() => import("@/features/accounts/ShipperManagementPage"));
export const VehicleManagementPage = lazy(() => import("@/features/fleet/VehicleManagementPage"));
export const RestrictedZonesPage = lazy(() => import("@/features/fleet/RestrictedZonesPage"));
export const MultiVehicleRoutingPage = lazy(() => import("@/features/dispatch/MultiVehicleRoutingPage"));
export const DispatchPage = lazy(() => import("@/features/dispatch/DispatchPage"));
export const KpiPage = lazy(() => import("@/features/analytics/KpiPage"));
