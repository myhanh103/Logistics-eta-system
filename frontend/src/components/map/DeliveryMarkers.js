import * as maplibregl from "maplibre-gl";
import { DELIVERY_STATUS_COLORS, isValidLatLng } from "@/config/mapConfig";
import { buildDeliveryPopupHtml, resolveStopVisualStatus } from "./DeliveryPopup";

export function syncDeliveryMarkers(
  map,
  markerRegistry,
  stops = [],
  { depot = null, origin = null, destination = null, nextStopId = null, delayRisk = null } = {},
) {
  if (!map) return;

  // Xóa marker cũ
  markerRegistry.forEach((m) => m.remove());
  markerRegistry.length = 0;

  const createPin = (lngLat, color, labelText, popupHtml, size = 26) => {
    const el = document.createElement("div");
    el.style.width = `${size}px`;
    el.style.height = `${size}px`;
    el.style.borderRadius = "9999px";
    el.style.backgroundColor = color;
    el.style.border = "2.5px solid #ffffff";
    el.style.boxShadow = "0 2px 6px rgba(15, 23, 42, 0.35)";
    el.style.color = "#ffffff";
    el.style.fontSize = "11px";
    el.style.fontWeight = "700";
    el.style.display = "flex";
    el.style.alignItems = "center";
    el.style.justifyContent = "center";
    el.style.cursor = "pointer";
    el.textContent = labelText;

    const marker = new maplibregl.Marker({ element: el, anchor: "center" }).setLngLat(lngLat);
    if (popupHtml) {
      marker.setPopup(new maplibregl.Popup({ offset: 14, maxWidth: "280px" }).setHTML(popupHtml));
    }
    marker.addTo(map);
    markerRegistry.push(marker);
  };

  if (depot && isValidLatLng(Number(depot.lat), Number(depot.lng))) {
    createPin(
      [Number(depot.lng), Number(depot.lat)],
      "#0f172a",
      "K",
      `<div style="font-size:12px;"><b>Kho xuất phát</b><br/>${Number(depot.lat).toFixed(5)}, ${Number(depot.lng).toFixed(5)}</div>`,
      26,
    );
  }

  if (origin && isValidLatLng(Number(origin.lat), Number(origin.lng))) {
    createPin(
      [Number(origin.lng), Number(origin.lat)],
      "#1d4ed8",
      "A",
      `<div style="font-size:12px;"><b>Điểm xuất phát</b>${origin.name ? `: ${origin.name}` : ""}</div>`,
      24,
    );
  }

  if (destination && isValidLatLng(Number(destination.lat), Number(destination.lng))) {
    createPin(
      [Number(destination.lng), Number(destination.lat)],
      "#15803d",
      "B",
      `<div style="font-size:12px;"><b>Điểm đến</b>${destination.name ? `: ${destination.name}` : ""}</div>`,
      24,
    );
  }

  stops.forEach((stop, idx) => {
    const lat = Number(stop.lat);
    const lng = Number(stop.lng);
    if (!isValidLatLng(lat, lng)) return;

    const visualStatus = resolveStopVisualStatus(stop, { nextStopId, delayRisk });
    const statusColor = (DELIVERY_STATUS_COLORS[visualStatus] || DELIVERY_STATUS_COLORS.PENDING).color;
    const seq = stop.sequence ?? idx + 1;
    const isNext = nextStopId && stop.order_id === nextStopId;
    const popupHtml = buildDeliveryPopupHtml(stop, idx, visualStatus);

    createPin([lng, lat], statusColor, String(seq), popupHtml, isNext ? 30 : 25);
  });
}
