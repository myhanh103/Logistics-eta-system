/**
 * Vẽ và cập nhật các tuyến đường GeoJSON (LineString) lên bản đồ MapLibre GL JS.
 */

const SOURCE_ID = "logistics-routes-source";
const LAYER_ID_SOLID = "logistics-routes-solid";
const LAYER_ID_DASHED = "logistics-routes-dashed";

export function syncRouteLayers(map, routesGeoJsonFeatures = [], onSelectRoute) {
  if (!map || !map.isStyleLoaded()) return;

  const featureCollection = {
    type: "FeatureCollection",
    features: routesGeoJsonFeatures,
  };

  const existingSource = map.getSource(SOURCE_ID);
  if (existingSource) {
    existingSource.setData(featureCollection);
    return;
  }

  map.addSource(SOURCE_ID, {
    type: "geojson",
    data: featureCollection,
  });

  map.addLayer({
    id: LAYER_ID_DASHED,
    type: "line",
    source: SOURCE_ID,
    filter: ["==", ["get", "dashed"], true],
    layout: {
      "line-join": "round",
      "line-cap": "round",
    },
    paint: {
      "line-color": ["coalesce", ["get", "color"], "#64748b"],
      "line-width": ["coalesce", ["get", "width"], 4],
      "line-opacity": ["coalesce", ["get", "opacity"], 0.85],
      "line-dasharray": [2, 2],
    },
  });

  map.addLayer({
    id: LAYER_ID_SOLID,
    type: "line",
    source: SOURCE_ID,
    filter: ["!=", ["get", "dashed"], true],
    layout: {
      "line-join": "round",
      "line-cap": "round",
    },
    paint: {
      "line-color": ["coalesce", ["get", "color"], "#1d4ed8"],
      "line-width": ["coalesce", ["get", "width"], 5],
      "line-opacity": ["coalesce", ["get", "opacity"], 0.95],
    },
  });

  if (onSelectRoute) {
    const handleClick = (e) => {
      const feature = e.features?.[0];
      const routeId = feature?.properties?.route_id;
      if (routeId) {
        onSelectRoute(routeId);
      }
    };
    [LAYER_ID_SOLID, LAYER_ID_DASHED].forEach((layerId) => {
      map.on("click", layerId, handleClick);
      map.on("mouseenter", layerId, () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", layerId, () => {
        map.getCanvas().style.cursor = "";
      });
    });
  }
}
