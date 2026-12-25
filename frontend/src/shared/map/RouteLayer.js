import { PALETTE } from "@/shared/palette";

const SOURCE_ID = "logistics-routes-source";
const LAYER_ID_SOLID = "logistics-routes-solid";
const LAYER_ID_DASHED = "logistics-routes-dashed";
const lastDataKey = new WeakMap();

export function syncRouteLayers(map, routesGeoJsonFeatures = [], onSelectRoute) {
  if (!map || !map.isStyleLoaded()) return;

  const featureCollection = {
    type: "FeatureCollection",
    features: routesGeoJsonFeatures,
  };

  const key = JSON.stringify(routesGeoJsonFeatures);
  const existingSource = map.getSource(SOURCE_ID);
  if (existingSource) {
    if (lastDataKey.get(map) !== key) {
      existingSource.setData(featureCollection);
      lastDataKey.set(map, key);
    }
    return;
  }
  lastDataKey.set(map, key);

  map.addSource(SOURCE_ID, {
    type: "geojson",
    data: featureCollection,
  });

  map.addLayer({
    id: `${LAYER_ID_SOLID}-casing`,
    type: "line",
    source: SOURCE_ID,
    filter: ["!=", ["get", "dashed"], true],
    layout: { "line-join": "round", "line-cap": "round" },
    paint: {
      "line-color": PALETTE.ink,
      "line-width": ["+", ["coalesce", ["get", "width"], 5], 2],
      "line-opacity": ["*", ["coalesce", ["get", "opacity"], 0.95], 0.7],
    },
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
      "line-color": ["coalesce", ["get", "color"], PALETTE.sand],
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
      "line-color": ["coalesce", ["get", "color"], PALETTE.primary],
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
