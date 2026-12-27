/**
 * Cấu hình tập trung cho hệ thống bản đồ OpenGIS Việt Nam (MapLibre GL JS).
 * Tài liệu tham khảo: https://maps.opengis.vn/docs/
 */

export const OPENGIS_BASE_URL = (import.meta.env.VITE_OPENGIS_BASE_URL || "https://maps.opengis.vn").replace(
  /\/+$/,
  "",
);

export const OPENGIS_ATTRIBUTION =
  "© OpenStreetMap contributors (ODbL) · Nền thế giới: Protomaps · Hành chính: thanglequoc (MIT), HuyChuong (CC BY 4.0) · Ảnh vệ tinh: Copernicus Sentinel-2 (ESA) · Địa hình: USGS SRTM · opengis.vn";

export const DEFAULT_MAP_CENTER = [106.7064, 10.7769]; // [lng, lat] TP.HCM
export const DEFAULT_MAP_ZOOM = 12;

export const MAP_STYLES = [
  {
    id: "standard",
    label: "Tiêu chuẩn",
    styleUrl: `${OPENGIS_BASE_URL}/styles/style-live.json`,
    rasterFallbackUrl: `${OPENGIS_BASE_URL}/raster/main/{z}/{x}/{y}.png`,
  },
  {
    id: "satellite",
    label: "Vệ tinh",
    styleUrl: `${OPENGIS_BASE_URL}/styles/style-satellite.json`,
    rasterFallbackUrl: `${OPENGIS_BASE_URL}/imagery/satellite/{z}/{x}/{y}.png`,
  },
  {
    id: "satellite_labels",
    label: "Vệ tinh + Nhãn",
    styleUrl: `${OPENGIS_BASE_URL}/styles/style-satellite-labels.json`,
    rasterFallbackUrl: `${OPENGIS_BASE_URL}/imagery/satellite/{z}/{x}/{y}.png`,
  },
  {
    id: "terrain",
    label: "Địa hình",
    styleUrl: `${OPENGIS_BASE_URL}/styles/style-terrain-labels.json`,
    rasterFallbackUrl: `${OPENGIS_BASE_URL}/imagery/terrain/{z}/{x}/{y}.png`,
  },
  {
    id: "dark",
    label: "Nền tối",
    styleUrl: `${OPENGIS_BASE_URL}/styles/style-osm-dark.json`,
    rasterFallbackUrl: `${OPENGIS_BASE_URL}/raster/osm-dark/{z}/{x}/{y}.png`,
  },
];

export function getMapStyleById(styleId) {
  return MAP_STYLES.find((s) => s.id === styleId) || MAP_STYLES[0];
}

export function buildOpenGisRasterStyle(style) {
  const sources = {
    "opengis-raster": {
      type: "raster",
      tiles: [style.rasterFallbackUrl],
      tileSize: 256,
      maxzoom: 20,
      attribution: OPENGIS_ATTRIBUTION,
    },
  };
  const layers = [
    {
      id: "opengis-raster-layer",
      type: "raster",
      source: "opengis-raster",
    },
  ];
  // Chế độ vệ tinh + nhãn: chồng thêm lớp nhãn/đường OpenGIS hoặc giữ ảnh vệ tinh rõ nét
  if (style.id === "satellite_labels") {
    sources["opengis-labels"] = {
      type: "raster",
      tiles: [`${OPENGIS_BASE_URL}/raster/main/{z}/{x}/{y}.png`],
      tileSize: 256,
      maxzoom: 20,
    };
    layers.push({
      id: "opengis-labels-layer",
      type: "raster",
      source: "opengis-labels",
      paint: { "raster-opacity": 0.45 },
    });
  }
  return {
    version: 8,
    sources,
    layers,
  };
}

export const DELIVERY_STATUS_COLORS = {
  COMPLETED: { color: "#16a34a", label: "Đã giao hàng" },
  IN_PROGRESS: { color: "#2563eb", label: "Đang thực hiện" },
  AT_RISK: { color: "#eab308", label: "Có nguy cơ giao trễ" },
  LATE: { color: "#dc2626", label: "Đã trễ hạn" },
  PENDING: { color: "#6b7280", label: "Chưa thực hiện" },
};

export function isValidLatLng(lat, lng) {
  return (
    typeof lat === "number" &&
    typeof lng === "number" &&
    Number.isFinite(lat) &&
    Number.isFinite(lng) &&
    lat >= -90 &&
    lat <= 90 &&
    lng >= -180 &&
    lng <= 180
  );
}
