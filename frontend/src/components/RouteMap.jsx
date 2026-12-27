import { useMemo } from "react";
import { routeColor } from "@/lib/routeColors";
import OpenGisMap from "@/components/map/OpenGisMap";
import { isValidLatLng } from "@/config/mapConfig";

export default function RouteMap({
  routes = [],
  recommendedRouteId = null,
  selectedRouteId = null,
  onSelectRoute,
  origin = null,
  destination = null,
  onMapClick,
}) {
  const routeFeatures = useMemo(() => {
    const validRoutes = routes.filter(
      (r) => Array.isArray(r.geometry?.coordinates) && r.geometry.coordinates.length >= 2,
    );

    const sorted = [...validRoutes].sort((a, b) => {
      const aScore = a.route_id === selectedRouteId ? 2 : a.route_id === recommendedRouteId ? 1 : 0;
      const bScore = b.route_id === selectedRouteId ? 2 : b.route_id === recommendedRouteId ? 1 : 0;
      return aScore - bScore;
    });

    return sorted.map((route) => {
      const isRecommended = route.route_id === recommendedRouteId;
      const isSelected = route.route_id === selectedRouteId;
      return {
        type: "Feature",
        properties: {
          route_id: route.route_id,
          color: routeColor(route.route_id, routes, recommendedRouteId),
          width: isSelected ? 7 : isRecommended ? 5 : 4,
          opacity: isSelected ? 1 : 0.85,
          dashed: !isRecommended,
        },
        geometry: {
          type: "LineString",
          coordinates: route.geometry.coordinates,
        },
      };
    });
  }, [routes, recommendedRouteId, selectedRouteId]);

  const toPoint = (place) =>
    place && isValidLatLng(Number(place.lat), Number(place.lng)) ? [Number(place.lng), Number(place.lat)] : null;

  const fitPoints = useMemo(() => {
    const fromRoutes = routeFeatures.flatMap((f) => f.geometry.coordinates);
    if (fromRoutes.length > 0) return fromRoutes;
    return [toPoint(origin), toPoint(destination)].filter(Boolean);
  }, [routeFeatures, origin, destination]);

  return (
    <OpenGisMap
      routeFeatures={routeFeatures}
      origin={origin}
      destination={destination}
      fitPoints={fitPoints}
      onSelectRoute={onSelectRoute}
      onMapClick={onMapClick}
      controlsPosition="bottom-right"
    />
  );
}
