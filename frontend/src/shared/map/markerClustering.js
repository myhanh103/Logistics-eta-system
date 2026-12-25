import * as maplibregl from "maplibre-gl";

export const CLUSTER_MIN_POINTS = 30;
export const CLUSTER_MAX_ZOOM = 14;
const CLUSTER_RADIUS_PX = 48;

export function clusterPoints(lngLats, project, radiusPx = CLUSTER_RADIUS_PX) {
  const cells = new Map();
  lngLats.forEach((ll, i) => {
    const { x, y } = project(ll);
    const key = `${Math.floor(x / radiusPx)}:${Math.floor(y / radiusPx)}`;
    if (!cells.has(key)) cells.set(key, []);
    cells.get(key).push(i);
  });
  return [...cells.values()].map((members) => {
    const lng = members.reduce((s, i) => s + lngLats[i][0], 0) / members.length;
    const lat = members.reduce((s, i) => s + lngLats[i][1], 0) / members.length;
    return { members, lngLat: [lng, lat] };
  });
}

function clusterElement(count) {
  const el = document.createElement("div");
  const size = count < 10 ? 30 : count < 50 ? 36 : 42;
  Object.assign(el.style, {
    width: `${size}px`,
    height: `${size}px`,
    borderRadius: "9999px",
    backgroundColor: "rgba(15, 23, 42, 0.85)",
    border: "3px solid rgba(255, 255, 255, 0.9)",
    color: "#ffffff",
    fontSize: "12px",
    fontWeight: "700",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    cursor: "pointer",
  });
  el.textContent = String(count);
  el.title = `${count} điểm giao — bấm để phóng to`;
  return el;
}

export function applyStopClustering(map, stopEntries, clusterMarkers) {
  clusterMarkers.forEach((m) => m.remove());
  clusterMarkers.length = 0;
  const show = (entry, visible) => {
    entry.el.style.visibility = visible ? "visible" : "hidden";
  };
  if (!map || stopEntries.length < CLUSTER_MIN_POINTS || map.getZoom() >= CLUSTER_MAX_ZOOM) {
    stopEntries.forEach((e) => show(e, true));
    return;
  }
  const groups = clusterPoints(
    stopEntries.map((e) => e.lngLat),
    (ll) => map.project(ll),
  );
  groups.forEach(({ members, lngLat }) => {
    members.forEach((i) => show(stopEntries[i], members.length === 1));
    if (members.length === 1) return;
    const el = clusterElement(members.length);
    el.addEventListener("click", () => map.easeTo({ center: lngLat, zoom: map.getZoom() + 2, duration: 350 }));
    clusterMarkers.push(new maplibregl.Marker({ element: el, anchor: "center" }).setLngLat(lngLat).addTo(map));
  });
}
