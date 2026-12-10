import React, { useEffect } from "react";
import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip, useMap } from "react-leaflet";

import { MapFrame } from "@/components/common";

const COLORS = {
  route: "#1d4ed8",
  planned: "#71717a",
  next: "#ea580c",
  vehicle: "#0f172a",
  vehicleStale: "#b45309",
  pending: "#71717a",
  done: "#15803d",
};

// Phóng bản đồ vừa xe + đường còn lại + các điểm giao
function FitBounds({ points, location }) {
  const map = useMap();
  const key = JSON.stringify(points);
  useEffect(() => {
    if (points.length === 1) map.setView(points[0], 15);
    else if (points.length > 1) map.fitBounds(points, { padding: [40, 40], maxZoom: 16 });
  }, [map, key]);
  // Không fit lại mỗi ping nếu xe vẫn nằm trong khung hiện tại.
  // Nếu GPS đi lệch tuyến, mở rộng khung để xe vẫn nhìn thấy.
  const lat = location?.lat;
  const lng = location?.lng;
  useEffect(() => {
    if (Number.isFinite(lat) && Number.isFinite(lng) && !map.getBounds().contains([lat, lng])) {
      map.fitBounds([...points, [lat, lng]], { padding: [40, 40], maxZoom: 16 });
    }
  }, [map, key, lat, lng]);
  return null;
}

export default function LiveVehicleMap({ location, stops = [], nextStopId, remainingGeometry, plannedGeometry, gpsIsStale = false, etaSource }) {
  const center = location ? [location.lat, location.lng] : [10.776, 106.706];
  // GeoJSON [lng, lat] -> Leaflet [lat, lng]
  const remaining = (remainingGeometry?.coordinates || []).map(([lng, lat]) => [lat, lng]);
  const planned = (plannedGeometry?.coordinates || []).map(([lng, lat]) => [lat, lng]);
  // Có đường dự kiến thì khung bản đồ cố định theo cả chuyến, không nhảy theo từng GPS
  const points = planned.length
    ? [...planned, ...stops.map((s) => [s.lat, s.lng])]
    : [...(location ? [[location.lat, location.lng]] : []), ...remaining, ...stops.map((s) => [s.lat, s.lng])];
  let pendingIndex = 0;

  return (
    <MapFrame>
      <MapContainer center={center} zoom={14} scrollWheelZoom style={{ height: "100%", width: "100%" }}>
        <TileLayer
          attribution="&copy; OpenStreetMap contributors"
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <FitBounds points={points} location={location} />

        {planned.length > 1 && (
          <Polyline positions={planned} pathOptions={{ color: COLORS.planned, weight: 4, opacity: 0.6, dashArray: "6 8" }}>
            <Tooltip sticky>Đường dự kiến của chuyến</Tooltip>
          </Polyline>
        )}

        {remaining.length > 1 && (
          <Polyline positions={remaining} pathOptions={{ color: COLORS.route, weight: 5, opacity: 0.8 }}>
            <Tooltip sticky>{etaSource === "FALLBACK_HAVERSINE" ? "Đường còn lại (ước lượng)" : "Đường còn lại"}</Tooltip>
          </Polyline>
        )}

        {stops.map((stop) => {
          const done = stop.status === "COMPLETED";
          const isNext = stop.order_id === nextStopId;
          if (!done) pendingIndex += 1;
          return (
            <CircleMarker
              key={stop.order_id}
              center={[stop.lat, stop.lng]}
              radius={isNext ? 10 : 7}
              pathOptions={{
                color: "#fff",
                weight: 2,
                fillColor: done ? COLORS.done : isNext ? COLORS.next : COLORS.pending,
                fillOpacity: 1,
              }}
            >
              <Tooltip direction="top" offset={[0, -6]}>
                {stop.order_id}
                {done ? " · đã giao" : isNext ? " · điểm tiếp theo" : ` · thứ ${pendingIndex}`}
              </Tooltip>
            </CircleMarker>
          );
        })}

        {/* Xe: chấm tròn thay cho ghim để không che điểm giao ở gần */}
        {location && (
          <CircleMarker
            center={[location.lat, location.lng]}
            radius={9}
            pathOptions={{ color: "#fff", weight: 3, fillColor: gpsIsStale ? COLORS.vehicleStale : COLORS.vehicle, fillOpacity: 1 }}
          >
            <Tooltip direction="left" offset={[-10, 0]} permanent>
              {gpsIsStale ? "Xe · vị trí cũ" : "Xe"}
            </Tooltip>
          </CircleMarker>
        )}
      </MapContainer>
    </MapFrame>
  );
}
