import { PALETTE } from "@/shared/palette";
import * as maplibregl from "maplibre-gl";
import { isValidLatLng } from "./mapConfig";
import { escapeHtml } from "@/shared/escapeHtml";
import { setVehicleIcon } from "./mapIcons";

export function syncDriverMarker(map, driverStateRef, location, lastTimestamp, vehicleType) {
  if (!map) return { valid: true };

  if (!location) {
    if (driverStateRef.current.marker) {
      driverStateRef.current.marker.remove();
      driverStateRef.current.marker = null;
    }
    return { valid: true };
  }

  const lat = Number(location.lat);
  const lng = Number(location.lng);
  if (!isValidLatLng(lat, lng)) {
    return { valid: false, reason: `Tọa độ GPS tài xế không hợp lệ: (${location.lat}, ${location.lng})` };
  }

  const target = [lng, lat];
  const popupHtml = `
    <div style="font-family:Inter,system-ui,sans-serif;font-size:12px;line-height:1.4;color:${PALETTE.ink};">
      <b>Vị trí tài xế hiện tại</b><br/>
      Cập nhật: ${lastTimestamp ? escapeHtml(lastTimestamp) : "Chưa có"}
    </div>
  `;

  if (!driverStateRef.current.marker) {
    const el = document.createElement("div");
    el.style.width = "36px";
    el.style.height = "36px";
    el.style.borderRadius = "9999px";
    el.style.backgroundColor = PALETTE.ink;
    el.style.border = "3px solid #ffffff";
    el.style.boxShadow = "0 0 0 4px rgba(29, 78, 216, 0.35)";
    el.style.color = "#ffffff";
    el.style.display = "flex";
    el.style.alignItems = "center";
    el.style.justifyContent = "center";
    setVehicleIcon(el, vehicleType);

    const popup = new maplibregl.Popup({ offset: 14 }).setHTML(popupHtml);
    const marker = new maplibregl.Marker({ element: el, anchor: "center" })
      .setLngLat(target)
      .setPopup(popup)
      .addTo(map);
    driverStateRef.current.marker = marker;
    driverStateRef.current.lngLat = target;
    return { valid: true };
  }

  const marker = driverStateRef.current.marker;
  setVehicleIcon(marker.getElement(), vehicleType);
  marker.getPopup()?.setHTML(popupHtml);

  const from = driverStateRef.current.lngLat || marker.getLngLat().toArray();
  if (driverStateRef.current.animId) {
    cancelAnimationFrame(driverStateRef.current.animId);
  }

  const durationMs = 450;
  const start = performance.now();
  const step = (now) => {
    const t = Math.min(1, (now - start) / durationMs);
    const eased = 1 - Math.pow(1 - t, 3);
    const curLng = from[0] + (target[0] - from[0]) * eased;
    const curLat = from[1] + (target[1] - from[1]) * eased;
    const pos = [curLng, curLat];
    marker.setLngLat(pos);
    driverStateRef.current.lngLat = pos;
    if (t < 1) {
      driverStateRef.current.animId = requestAnimationFrame(step);
    } else {
      driverStateRef.current.lngLat = target;
      driverStateRef.current.animId = null;
    }
  };
  driverStateRef.current.animId = requestAnimationFrame(step);
  return { valid: true };
}
