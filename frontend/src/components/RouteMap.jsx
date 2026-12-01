
import React, { useEffect, useMemo } from "react";

import {
  MapContainer,
  TileLayer,
  Polyline,
  CircleMarker,
  Tooltip,
  useMap,
  useMapEvents
} from "react-leaflet";
import { routeColor } from "@/lib/routeColors";

import "leaflet/dist/leaflet.css";

const DEFAULT_CENTER = [10.78, 106.71];

// OSRM: [lng, lat] -> Leaflet: [lat, lng]
function convertCoordinates(coordinates = []) {
  return coordinates
    .filter(
      (point) =>
        Array.isArray(point) &&
        point.length >= 2 &&
        Number.isFinite(point[0]) &&
        Number.isFinite(point[1])
    )
    .map(([lng, lat]) => [lat, lng]);
}

// Bấm lên bản đồ để chọn điểm (màn hình nhập chuyến đi)
function ClickHandler({ onMapClick }) {
  useMapEvents({
    click: (event) => onMapClick?.(event.latlng)
  });
  return null;
}

// Tự phóng bản đồ để thấy tất cả tuyến đường (hoặc các điểm đã chọn)
function MapBounds({ routes, points = [] }) {
  const map = useMap();

  useEffect(() => {
    map.invalidateSize();

    const routePoints = routes.flatMap(
      (route) => route.positions
    );
    const allPoints = routePoints.length > 0 ? routePoints : points;

    if (allPoints.length === 1) {
      map.setView(allPoints[0], Math.max(map.getZoom(), 14));
      return;
    }

    if (allPoints.length > 0) {
      map.fitBounds(allPoints, {
        padding: [35, 35],
        maxZoom: 15
      });
    }
  }, [map, routes, JSON.stringify(points)]);

  return null;
}

export default function RouteMap({
  routes = [],
  recommendedRouteId = null,
  selectedRouteId = null,
  onSelectRoute,
  origin = null,
  destination = null,
  onMapClick
}) {
  const preparedRoutes = useMemo(() => {
    return routes
      .map((route) => ({
        ...route,
        positions: convertCoordinates(
          route.geometry?.coordinates || []
        )
      }))
      .filter((route) => route.positions.length >= 2)

      // Vẽ tuyến đề xuất trước.
      // Tuyến thay thế được vẽ sau để không bị che.
      .sort((a, b) => {
        const aBest =
          a.route_id === recommendedRouteId ? 1 : 0;

        const bBest =
          b.route_id === recommendedRouteId ? 1 : 0;

        return bBest - aBest;
      });
  }, [routes, recommendedRouteId]);

  const firstRoute = preparedRoutes[0];

  // Có tuyến: lấy điểm đầu/cuối của tuyến. Chưa có tuyến: dùng điểm người dùng đã chọn.
  const toLatLng = (place) =>
    place && Number.isFinite(place.lat) && Number.isFinite(place.lng)
      ? [place.lat, place.lng]
      : null;

  const startPoint = firstRoute?.positions[0] ?? toLatLng(origin);

  const endPoint =
    firstRoute?.positions[
      firstRoute.positions.length - 1
    ] ?? toLatLng(destination);

  const chosenPoints = [toLatLng(origin), toLatLng(destination)].filter(Boolean);

  return (
    <div className="h-full w-full">
      <MapContainer
        center={DEFAULT_CENTER}
        zoom={13}
        scrollWheelZoom={true}
        style={{
          height: "100%",
          width: "100%"
        }}
      >
        <TileLayer
          attribution={
            '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          }
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        />

        <MapBounds routes={preparedRoutes} points={chosenPoints} />

        {onMapClick && <ClickHandler onMapClick={onMapClick} />}

        {/* Vẽ tuyến đang chọn sau cùng để nằm trên các tuyến khác */}
        {[...preparedRoutes]
          .sort((a, b) => (a.route_id === selectedRouteId) - (b.route_id === selectedRouteId))
          .map((route) => {
          const isRecommended =
            route.route_id === recommendedRouteId;

          const isSelected =
            route.route_id === selectedRouteId;

          return (
            <Polyline
              key={route.route_id}
              positions={route.positions}
              pathOptions={{
                // Tuyến đề xuất: xanh đậm; tuyến thay thế: mỗi tuyến một màu
                color: routeColor(route.route_id, routes, recommendedRouteId),

                weight: isSelected
                  ? 8
                  : isRecommended
                    ? 6
                    : 5,

                opacity: isSelected ? 1 : 0.85,

                // Nét đứt để nhận diện tuyến khác
                dashArray: isRecommended
                  ? undefined
                  : "9 8"
              }}
              eventHandlers={{
                click: () => {
                  onSelectRoute?.(route.route_id);
                }
              }}
            >
              <Tooltip sticky>
                Tuyến {route.route_id}
                {" — "}
                {route.distance_km} km
                {" — "}
                {route.predicted_duration_min ?? route.osrm_duration_min} phút
                {isRecommended ? " — Đề xuất" : ""}
              </Tooltip>
            </Polyline>
          );
          })}

        {startPoint && (
          <CircleMarker
            center={startPoint}
            radius={9}
            pathOptions={{
              color: "#ffffff",
              weight: 3,
              fillColor: "#1d4ed8",
              fillOpacity: 1
            }}
          >
            <Tooltip>Điểm xuất phát{origin?.name ? `: ${origin.name}` : ""}</Tooltip>
          </CircleMarker>
        )}

        {endPoint && (
          <CircleMarker
            center={endPoint}
            radius={9}
            pathOptions={{
              color: "#ffffff",
              weight: 3,
              fillColor: "#15803d",
              fillOpacity: 1
            }}
          >
            <Tooltip>Điểm đến{destination?.name ? `: ${destination.name}` : ""}</Tooltip>
          </CircleMarker>
        )}
      </MapContainer>
    </div>
  );
}
