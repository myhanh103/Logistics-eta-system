// Các trang tải theo nhu cầu (code-splitting theo route) — tách riêng khỏi main.jsx để
// eslint-plugin-react-refresh không cảnh báo "file nên chỉ export component" cho main.jsx
// (nơi còn export thêm component App cho createRoot ở cuối file).
import { lazy } from "react";

export const HomeDashboardPage = lazy(() => import("./HomeDashboardPage"));
export const RouteComparePage = lazy(() => import("./RouteComparePage"));
export const TrafficDashboard = lazy(() => import("./TrafficDashboard"));
export const MultiStopPage = lazy(() => import("./MultiStopPage"));
export const LiveTrackingPage = lazy(() => import("./LiveTrackingPage"));
export const ModelEvaluationPage = lazy(() => import("./ModelEvaluationPage"));
export const ShipperApprovalPage = lazy(() => import("./ShipperApprovalPage"));
export const ShipperManagementPage = lazy(() => import("./ShipperManagementPage"));
export const VehicleManagementPage = lazy(() => import("./VehicleManagementPage"));
export const RestrictedZonesPage = lazy(() => import("./RestrictedZonesPage"));
export const MultiVehicleRoutingPage = lazy(() => import("./MultiVehicleRoutingPage"));
