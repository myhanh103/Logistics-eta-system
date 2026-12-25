import { PALETTE } from "@/shared/palette";
import { useMemo } from "react";
import { MapFrame } from "@/shared/common";
import OpenGisMap from "@/shared/map/OpenGisMap";
import { isValidLatLng } from "@/shared/map/mapConfig";

export default function MultiStopMap({ depot, stops = [], routeGeometry = null, onMapClick = null, className = "" }) {
  const routeFeatures = useMemo(() => {
    if (routeGeometry?.coordinates?.length > 1) {
      return [
        {
          type: "Feature",
          properties: {
            route_id: "multistop_osrm",
            color: PALETTE.primary,
            width: 5,
            opacity: 0.95,
            dashed: false,
          },
          geometry: routeGeometry,
        },
      ];
    }
    return [];
  }, [routeGeometry]);

  const fitPoints = useMemo(() => {
    const pts = [];
    if (routeGeometry?.coordinates?.length) {
      pts.push(...routeGeometry.coordinates);
    }
    if (depot && isValidLatLng(Number(depot.lat), Number(depot.lng))) {
      pts.push([Number(depot.lng), Number(depot.lat)]);
    }
    stops.forEach((s) => {
      if (isValidLatLng(Number(s.lat), Number(s.lng))) {
        pts.push([Number(s.lng), Number(s.lat)]);
      }
    });
    return pts;
  }, [depot, stops, routeGeometry]);

  return (
    <MapFrame className={className}>
      <OpenGisMap
        routeFeatures={routeFeatures}
        depot={depot}
        stops={stops}
        fitPoints={fitPoints}
        onMapClick={onMapClick}
      />
    </MapFrame>
  );
}
