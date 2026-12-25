import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import RouteComparePage from "../RouteComparePage";

vi.mock("../RouteMap", () => ({ default: () => null }));
vi.mock("@/features/places/LocationField", () => ({ default: () => null }));
const line = { type: "LineString", coordinates: [] };
vi.mock("@/features/dispatch/routesApi", () => ({
  compareRoutes: vi.fn(async () => ({
    recommended_route_id: "R01",
    candidate_routes: [
      { route_id: "R01", distance_km: 4, osrm_duration_min: 9, predicted_duration_min: 12, geometry: line },
      { route_id: "R02", distance_km: 7, osrm_duration_min: 11, predicted_duration_min: 15, geometry: line },
    ],
  })),
}));

it("dùng đúng tuyến người dùng chọn, không quay về tuyến đề xuất", async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RouteComparePage />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: /Tìm và so sánh/ }));
  fireEvent.click(await screen.findByRole("button", { name: /Tuyến R02/ }));
  fireEvent.click(screen.getByRole("button", { name: /Dùng tuyến R02/ }));
  expect(screen.getByText("Tuyến đường bạn đã chọn")).toBeTruthy();
  expect(screen.getAllByText(/7,?0? km|7 km/).length).toBeGreaterThan(0);
  expect(screen.getByText(/Chậm hơn tuyến đề xuất 3/)).toBeTruthy();
});
