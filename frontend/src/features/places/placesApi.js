import { extApiRequest } from "@/shared/api";
import { reversePlace } from "./geocodeApi";

export const suggestPlaces = (q) => extApiRequest(`/places/suggest?${new URLSearchParams({ q })}`);

export async function describePoint(lat, lng) {
  const [area, found] = await Promise.all([
    extApiRequest(`/places/at?${new URLSearchParams({ lat, lng })}`),
    reversePlace(lat, lng).catch(() => null),
  ]);
  const street = found?.display_name ? found.name : "";
  return {
    lat,
    lng,
    ok: area.ok,
    message: area.message,
    name: [street, area.commune].filter((v, i, all) => v && !(i && all[0]?.includes(v))).join(", ") || "Điểm đã chọn",
  };
}
