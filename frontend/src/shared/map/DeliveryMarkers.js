import { PALETTE } from "@/shared/palette";
import * as maplibregl from "maplibre-gl";
import { DELIVERY_STATUS_COLORS, isValidLatLng } from "./mapConfig";
import { escapeHtml } from "@/shared/escapeHtml";
import { iconSvg } from "./mapIcons";
import { buildDeliveryPopupHtml, resolveStopVisualStatus } from "./DeliveryPopup";

function pinElement() {
  const el = document.createElement("div");
  Object.assign(el.style, {
    borderRadius: "9999px",
    border: "2.5px solid #ffffff",
    boxShadow: "0 2px 6px rgba(15, 23, 42, 0.35)",
    color: "#ffffff",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    cursor: "pointer",
  });
  return el;
}

const STOP_ICONS = { COMPLETED: "DONE", FAILED: "FAILED", CANCELLED: "FAILED" };

const orderBadge = (n) =>
  `<span style="position:absolute;top:-7px;right:-7px;min-width:16px;height:16px;padding:0 3px;border-radius:99px;background:#fff;color:${PALETTE.ink};font:700 10px/16px Inter,system-ui,sans-serif;text-align:center;box-shadow:0 1px 3px rgba(15,23,42,.4)">${escapeHtml(n)}</span>`;

export function syncDeliveryMarkers(
  map,
  registry,
  stops = [],
  { depot = null, origin = null, destination = null, nextStopId = null, delayRisk = null } = {},
) {
  if (!map) return [];
  const seen = new Set();
  const stopEntries = [];

  const upsert = (key, lngLat, color, icon, html, size, isStop, order = null) => {
    seen.add(key);
    let entry = registry.get(key);
    if (!entry) {
      const popup = new maplibregl.Popup({ offset: 14, maxWidth: "280px" }).setHTML(html);
      const el = pinElement();
      const marker = new maplibregl.Marker({ element: el, anchor: "center" })
        .setLngLat(lngLat)
        .setPopup(popup)
        .addTo(map);
      entry = { marker, popup, html, el };
      registry.set(key, entry);
    } else {
      entry.marker.setLngLat(lngLat);
      if (entry.html !== html) {
        entry.popup.setHTML(html);
        entry.html = html;
      }
    }
    Object.assign(entry.el.style, { width: `${size}px`, height: `${size}px`, backgroundColor: color });
    const face = iconSvg(icon, Math.round(size * 0.58)) + (order == null ? "" : orderBadge(order));
    if (entry.face !== face) {
      entry.el.innerHTML = face;
      entry.face = face;
    }
    entry.lngLat = lngLat;
    if (isStop) stopEntries.push(entry);
  };

  const fixed = [
    [depot, "depot", PALETTE.sidebar, "DEPOT", "Kho xuất phát", 32],
    [origin, "origin", PALETTE.primary, "START", "Điểm xuất phát", 28],
    [destination, "destination", PALETTE.success, "END", "Điểm đã chọn", 30],
  ];
  fixed.forEach(([p, key, color, icon, title, size]) => {
    if (!p || !isValidLatLng(Number(p.lat), Number(p.lng))) return;
    const lat = Number(p.lat);
    const lng = Number(p.lng);
    const detail = escapeHtml(p.name || "");
    upsert(
      key,
      [lng, lat],
      color,
      icon,
      `<div style="font-size:12px;"><b>${title}</b><br/>${detail}</div>`,
      size,
      false,
    );
  });

  stops.forEach((stop, idx) => {
    const lat = Number(stop.lat);
    const lng = Number(stop.lng);
    if (!isValidLatLng(lat, lng)) return;
    const visualStatus = resolveStopVisualStatus(stop, { nextStopId, delayRisk });
    const color = (DELIVERY_STATUS_COLORS[visualStatus] || DELIVERY_STATUS_COLORS.PENDING).color;
    const seq = stop.sequence ?? idx + 1;
    const isNext = nextStopId && stop.order_id === nextStopId;
    const key = `stop:${stop.key ?? `${stop.order_id}:${idx}`}`;
    upsert(
      key,
      [lng, lat],
      color,
      STOP_ICONS[visualStatus] || "PACKAGE",
      buildDeliveryPopupHtml(stop, idx, visualStatus),
      isNext ? 34 : 28,
      true,
      stop.vehicle ? null : seq,
    );
  });

  for (const [key, entry] of registry) {
    if (!seen.has(key)) {
      entry.marker.remove();
      registry.delete(key);
    }
  }
  return stopEntries;
}
