import { useMemo } from "react";
import { MapFrame } from "@/components/common";
import OpenGisMap from "@/components/map/OpenGisMap";
import { isValidLatLng } from "@/config/mapConfig";

export default function LiveVehicleMap({
  location,
  stops = [],
  nextStopId,
  delayRisk = null,
  lastTimestamp = null,
  remainingGeometry,
  plannedGeometry,
}) {
  const routeFeatures = useMemo(() => {
    const features = [];
    if (plannedGeometry?.coordinates?.length > 1) {
      features.push({
        type: "Feature",
        properties: {
          route_id: "planned",
          color: "#71717a",
          width: 4,
          opacity: 0.65,
          dashed: true,
        },
        geometry: plannedGeometry,
      });
    }
    if (remainingGeometry?.coordinates?.length > 1) {
      features.push({
        type: "Feature",
        properties: {
          route_id: "remaining",
          color: "#1d4ed8",
          width: 5,
          opacity: 0.9,
          dashed: false,
        },
        geometry: remainingGeometry,
      });
    }
    return features;
  }, [plannedGeometry, remainingGeometry]);

  // Có đường dự kiến thì khung bản đồ cố định theo cả chuyến, không nhảy theo từng GPS
  const fitPoints = useMemo(() => {
    const pts = [];
    if (plannedGeometry?.coordinates?.length) {
      pts.push(...plannedGeometry.coordinates);
    } else {
      if (remainingGeometry?.coordinates?.length) {
        pts.push(...remainingGeometry.coordinates);
      }
      if (location && isValidLatLng(Number(location.lat), Number(location.lng))) {
        pts.push([Number(location.lng), Number(location.lat)]);
      }
    }
    stops.forEach((s) => {
      if (isValidLatLng(Number(s.lat), Number(s.lng))) {
        pts.push([Number(s.lng), Number(s.lat)]);
      }
    });
    return pts;
  }, [plannedGeometry, remainingGeometry, location, stops]);

  return (
    <MapFrame>
      <OpenGisMap
        routeFeatures={routeFeatures}
        stops={stops}
        nextStopId={nextStopId}
        delayRisk={delayRisk}
        driverLocation={location}
        lastTimestamp={lastTimestamp}
        fitPoints={fitPoints}
        controlsPosition="top-right"
      />
    </MapFrame>
  );
}
