import { useEffect, useRef, useState } from "react";
import * as maplibregl from "maplibre-gl";
import maplibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import { Protocol } from "pmtiles";
import { AlertTriangle, RefreshCw } from "lucide-react";

import {
  DEFAULT_MAP_CENTER,
  DEFAULT_MAP_ZOOM,
  OPENGIS_ATTRIBUTION,
  buildOpenGisRasterStyle,
  getMapStyleById,
  isValidLatLng,
} from "./mapConfig";
import MapControls from "./MapControls";
import { syncRouteLayers } from "./RouteLayer";
import { syncDeliveryMarkers } from "./DeliveryMarkers";
import { syncDriverMarker } from "./DriverMarker";
import { applyStopClustering } from "./markerClustering";
import { buildFleetRouteFeatures, syncFleetVehicleMarkers } from "./FleetVehicleMarkers";

let protocolRegistered = false;
function ensureMapLibreSetup() {
  if (protocolRegistered) return;
  protocolRegistered = true;
  if (typeof maplibregl.setWorkerUrl === "function") {
    maplibregl.setWorkerUrl(maplibreWorkerUrl);
  }
  const protocol = new Protocol();
  maplibregl.addProtocol("pmtiles", protocol.tile);
}

export default function OpenGisMap({
  routeFeatures = [],
  stops = [],
  depot = null,
  origin = null,
  destination = null,
  nextStopId = null,
  delayRisk = null,
  driverLocation = null,
  lastTimestamp = null,
  vehicleType = null,
  routes = null,
  fitPoints = [],
  onSelectRoute = null,
  onMapClick = null,
  defaultStyleId = "standard",
  className = "",
}) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const markersRef = useRef(new Map());
  const fleetMarkersRef = useRef(new Map());
  const stopEntriesRef = useRef([]);
  const clusterMarkersRef = useRef([]);
  const driverRef = useRef({ marker: null, lngLat: null, animId: null });

  const [styleId, setStyleId] = useState(defaultStyleId);
  const [mapError, setMapError] = useState("");
  const [loading, setLoading] = useState(true);
  const [gpsWarning, setGpsWarning] = useState("");
  const fallbackUsedRef = useRef({});
  const currentStyleIdRef = useRef(defaultStyleId);

  const latestDataRef = useRef({});
  latestDataRef.current = {
    routeFeatures,
    stops,
    depot,
    origin,
    destination,
    nextStopId,
    delayRisk,
    driverLocation,
    lastTimestamp,
    vehicleType,
    routes,
    onSelectRoute,
    onMapClick,
  };

  const renderAllOverlays = () => {
    const map = mapRef.current;
    if (!map) return;
    const data = latestDataRef.current;

    if (map.isStyleLoaded()) {
      const fleetFeatures = data.routes ? buildFleetRouteFeatures(data.routes) : [];
      syncRouteLayers(map, [...data.routeFeatures, ...fleetFeatures], data.onSelectRoute);
    }
    stopEntriesRef.current = syncDeliveryMarkers(map, markersRef.current, data.stops, {
      depot: data.depot,
      origin: data.origin,
      destination: data.destination,
      nextStopId: data.nextStopId,
      delayRisk: data.delayRisk,
    });
    applyStopClustering(map, stopEntriesRef.current, clusterMarkersRef.current);
    const driverRes = syncDriverMarker(map, driverRef, data.driverLocation, data.lastTimestamp, data.vehicleType);
    setGpsWarning(driverRes.valid ? "" : driverRes.reason);
    syncFleetVehicleMarkers(map, fleetMarkersRef.current, data.routes || []);
  };

  useEffect(() => {
    if (!containerRef.current) return;
    ensureMapLibreSetup();
    const markers = markersRef.current;
    const fleetMarkers = fleetMarkersRef.current;
    const initialStyle = getMapStyleById(styleId);

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: initialStyle.styleUrl,
      center: DEFAULT_MAP_CENTER,
      zoom: DEFAULT_MAP_ZOOM,
      maxZoom: 20,
      attributionControl: false,
    });

    map.addControl(new maplibregl.NavigationControl({ showCompass: true }), "top-left");
    map.addControl(
      new maplibregl.AttributionControl({ compact: false, customAttribution: OPENGIS_ATTRIBUTION }),
      "bottom-left",
    );

    map.on("style.load", () => {
      setMapError("");
      setLoading(false);
      renderAllOverlays();
    });

    map.on("moveend", () => applyStopClustering(map, stopEntriesRef.current, clusterMarkersRef.current));

    map.on("click", (e) => {
      latestDataRef.current.onMapClick?.({ lat: e.lngLat.lat, lng: e.lngLat.lng });
    });

    map.on("error", (e) => {
      const sid = currentStyleIdRef.current;
      const errUrl = String(e?.error?.url || e?.sourceId || "");
      if (
        !fallbackUsedRef.current[sid] &&
        (errUrl.includes("vietnam_all") || errUrl.includes("styles") || !e?.sourceId || e?.sourceId === "vietnam")
      ) {
        fallbackUsedRef.current[sid] = true;
        const st = getMapStyleById(sid);
        map.setStyle(buildOpenGisRasterStyle(st));
        return;
      }
      const status = e?.error?.status;
      if (status && status >= 400) {
        setLoading(false);
        setMapError("Không thể tải dữ liệu bản đồ từ OpenGIS Việt Nam. Vui lòng kiểm tra kết nối mạng hoặc thử lại.");
      } else if (!map.isStyleLoaded()) {
        setLoading(false);
        setMapError("Dịch vụ bản đồ OpenGIS Việt Nam hiện không phản hồi.");
      }
    });

    const resizeObserver = new ResizeObserver(() => {
      map.resize();
    });
    resizeObserver.observe(containerRef.current);

    mapRef.current = map;

    return () => {
      resizeObserver.disconnect();
      if (driverRef.current.animId) {
        cancelAnimationFrame(driverRef.current.animId);
      }
      markers.forEach((e) => e.marker.remove());
      markers.clear();
      fleetMarkers.forEach((e) => e.marker.remove());
      fleetMarkers.clear();
      clusterMarkersRef.current.forEach((m) => m.remove());
      clusterMarkersRef.current = [];
      driverRef.current.marker?.remove();
      driverRef.current.marker = null;
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleChangeStyle = (nextStyleId) => {
    currentStyleIdRef.current = nextStyleId;
    setStyleId(nextStyleId);
    setMapError("");
    setLoading(true);
    const map = mapRef.current;
    if (!map) return;
    const nextStyle = getMapStyleById(nextStyleId);
    if (fallbackUsedRef.current[nextStyleId]) {
      map.setStyle(buildOpenGisRasterStyle(nextStyle));
    } else {
      map.setStyle(nextStyle.styleUrl);
    }
  };

  useEffect(() => {
    renderAllOverlays();
  }, [
    routeFeatures,
    stops,
    depot,
    origin,
    destination,
    nextStopId,
    delayRisk,
    driverLocation,
    lastTimestamp,
    vehicleType,
    routes,
  ]);

  const fitKey = JSON.stringify(fitPoints);
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const valid = fitPoints
      .map((p) => (Array.isArray(p) ? [Number(p[0]), Number(p[1])] : [Number(p?.lng), Number(p?.lat)]))
      .filter(([lng, lat]) => isValidLatLng(lat, lng));

    if (valid.length === 1) {
      map.easeTo({ center: valid[0], zoom: Math.max(map.getZoom(), 14), duration: 400 });
    } else if (valid.length > 1) {
      const bounds = valid.reduce((b, coord) => b.extend(coord), new maplibregl.LngLatBounds(valid[0], valid[0]));
      map.fitBounds(bounds, { padding: 48, maxZoom: 15, duration: 450 });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fitKey]);

  return (
    <div className={`relative z-0 h-full w-full ${className}`}>
      <div ref={containerRef} className="h-full w-full" />

      {loading && !mapError && (
        <div
          role="status"
          className="bg-background/60 text-muted-foreground pointer-events-none absolute inset-0 z-10 flex items-center justify-center gap-2 text-xs font-medium"
        >
          <RefreshCw className="size-3.5 animate-spin" />
          Đang tải bản đồ OpenGIS…
        </div>
      )}

      <div className="absolute top-3 right-3 z-10 max-w-[calc(100%-4.5rem)]">
        <MapControls activeStyleId={styleId} onChangeStyle={handleChangeStyle} />
      </div>

      {gpsWarning && (
        <div className="bg-warning/95 text-warning-foreground absolute top-3 left-14 z-10 flex items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium shadow">
          <AlertTriangle className="size-3.5 shrink-0" />
          <span>{gpsWarning}</span>
        </div>
      )}

      {mapError && (
        <div
          role="alert"
          className="bg-destructive/95 text-destructive-foreground absolute top-1/2 left-1/2 z-20 flex w-max max-w-[calc(100%-1.5rem)] -translate-x-1/2 -translate-y-1/2 flex-wrap items-center gap-2 rounded-md px-2.5 py-1.5 text-xs shadow-md"
        >
          <span className="flex items-center gap-2">
            <AlertTriangle className="size-4 shrink-0" />
            {mapError}
          </span>
          <button
            type="button"
            onClick={() => handleChangeStyle(styleId)}
            className="bg-destructive-foreground text-destructive hover:bg-destructive-foreground/90 inline-flex items-center gap-1 rounded px-2 py-1 font-semibold"
          >
            <RefreshCw className="size-3" />
            Thử lại
          </button>
        </div>
      )}
    </div>
  );
}
