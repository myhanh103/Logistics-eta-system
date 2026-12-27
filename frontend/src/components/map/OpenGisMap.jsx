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
} from "@/config/mapConfig";
import MapControls from "./MapControls";
import { syncRouteLayers } from "./RouteLayer";
import { syncDeliveryMarkers } from "./DeliveryMarkers";
import { syncDriverMarker } from "./DriverMarker";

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
  fitPoints = [],
  onSelectRoute = null,
  onMapClick = null,
  controlsPosition = "bottom-right",
  defaultStyleId = "standard",
  className = "",
}) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const markersRef = useRef([]);
  const driverRef = useRef({ marker: null, lngLat: null, animId: null });

  const [styleId, setStyleId] = useState(defaultStyleId);
  const [mapError, setMapError] = useState("");
  const [gpsWarning, setGpsWarning] = useState("");
  const fallbackUsedRef = useRef({});
  const currentStyleIdRef = useRef(defaultStyleId);

  // Lưu props mới nhất vào ref để khi đổi style (style.load) vẽ lại đầy đủ dữ liệu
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
    onSelectRoute,
    onMapClick,
  };

  const renderAllOverlays = () => {
    const map = mapRef.current;
    if (!map) return;
    const data = latestDataRef.current;

    if (map.isStyleLoaded()) {
      syncRouteLayers(map, data.routeFeatures, data.onSelectRoute);
    }
    syncDeliveryMarkers(map, markersRef.current, data.stops, {
      depot: data.depot,
      origin: data.origin,
      destination: data.destination,
      nextStopId: data.nextStopId,
      delayRisk: data.delayRisk,
    });
    const driverRes = syncDriverMarker(map, driverRef, data.driverLocation, data.lastTimestamp);
    setGpsWarning(driverRes.valid ? "" : driverRes.reason);
  };

  // Khởi tạo MapLibre GL JS đúng một lần
  useEffect(() => {
    if (!containerRef.current) return;
    ensureMapLibreSetup();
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
      new maplibregl.AttributionControl({ compact: true, customAttribution: OPENGIS_ATTRIBUTION }),
      "bottom-left",
    );

    map.on("style.load", () => {
      setMapError("");
      renderAllOverlays();
    });

    map.on("click", (e) => {
      latestDataRef.current.onMapClick?.({ lat: e.lngLat.lat, lng: e.lngLat.lng });
    });

    map.on("error", (e) => {
      const sid = currentStyleIdRef.current;
      const errUrl = String(e?.error?.url || e?.sourceId || "");
      // Nếu vector tile (vietnam_all) bị lỗi CORS/mạng, tự động chuyển sang Raster Style của OpenGIS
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
        setMapError("Không thể tải dữ liệu bản đồ từ OpenGIS Việt Nam. Vui lòng kiểm tra kết nối mạng hoặc thử lại.");
      } else if (!map.isStyleLoaded()) {
        setMapError("Dịch vụ bản đồ OpenGIS Việt Nam hiện không phản hồi.");
      }
    });

    // Tự động resize khi container thay đổi (chuyển tab hoặc màn hình nhỏ)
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
      markersRef.current.forEach((m) => m.remove());
      markersRef.current = [];
      driverRef.current.marker?.remove();
      driverRef.current.marker = null;
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Đổi chế độ bản đồ mà không hủy map hay mất dữ liệu
  const handleChangeStyle = (nextStyleId) => {
    currentStyleIdRef.current = nextStyleId;
    setStyleId(nextStyleId);
    setMapError("");
    const map = mapRef.current;
    if (!map) return;
    const nextStyle = getMapStyleById(nextStyleId);
    if (fallbackUsedRef.current[nextStyleId]) {
      map.setStyle(buildOpenGisRasterStyle(nextStyle));
    } else {
      map.setStyle(nextStyle.styleUrl);
    }
  };

  // Cập nhật các lớp GeoJSON & Marker khi dữ liệu thay đổi
  useEffect(() => {
    renderAllOverlays();
  }, [routeFeatures, stops, depot, origin, destination, nextStopId, delayRisk, driverLocation, lastTimestamp]);

  // Tự động căn chỉnh khung nhìn theo khu vực các điểm giao hàng / tuyến đường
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

  const controlsPosClass =
    controlsPosition === "top-right"
      ? "top-3 right-3"
      : controlsPosition === "top-left"
        ? "top-3 left-14"
        : "bottom-8 right-3";

  return (
    <div className={`relative z-0 h-full w-full ${className}`}>
      <div ref={containerRef} className="h-full w-full" />

      <div className={`absolute z-10 max-w-[calc(100%-1.5rem)] ${controlsPosClass}`}>
        <MapControls activeStyleId={styleId} onChangeStyle={handleChangeStyle} />
      </div>

      {gpsWarning && (
        <div className="bg-warning/95 text-warning-foreground absolute top-3 left-14 z-10 flex items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium shadow">
          <AlertTriangle className="size-3.5 shrink-0" />
          <span>{gpsWarning}</span>
        </div>
      )}

      {mapError && (
        <div className="bg-destructive/95 text-destructive-foreground absolute bottom-3 left-3 z-20 flex max-w-[calc(100%-1.5rem)] flex-wrap items-center gap-2 rounded-md px-2.5 py-1.5 text-xs shadow-md">
          <span className="flex items-center gap-2">
            <AlertTriangle className="size-4 shrink-0" />
            {mapError}
          </span>
          <button
            type="button"
            onClick={() => handleChangeStyle(styleId)}
            className="bg-background/20 hover:bg-background/30 inline-flex items-center gap-1 rounded px-2 py-1 font-medium"
          >
            <RefreshCw className="size-3" />
            Thử lại
          </button>
        </div>
      )}
    </div>
  );
}
