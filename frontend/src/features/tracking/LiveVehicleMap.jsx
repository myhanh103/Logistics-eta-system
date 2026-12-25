import { PALETTE } from "@/shared/palette";
import { useMemo } from "react";
import { MapFrame } from "@/shared/common";
import OpenGisMap from "@/shared/map/OpenGisMap";
import { isValidLatLng } from "@/shared/map/mapConfig";

export default function LiveVehicleMap({
  location,
  stops = [],
  nextStopId,
  delayRisk = null,
  lastTimestamp = null,
  vehicleType = null,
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
          color: PALETTE.sand,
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
          color: PALETTE.primary,
          width: 5,
          opacity: 0.9,
          dashed: false,
        },
        geometry: remainingGeometry,
      });
    }
    return features;
  }, [plannedGeometry, remainingGeometry]);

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
        vehicleType={vehicleType}
        fitPoints={fitPoints}
      />
    </MapFrame>
  );
}
