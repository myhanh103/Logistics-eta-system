// Sửa icon Marker mặc định của Leaflet khi build bằng Vite
// (Leaflet tự đoán đường dẫn ảnh, bị sai sau khi bundle nên marker không hiện).
import L from "leaflet";
import iconRetinaUrl from "leaflet/dist/images/marker-icon-2x.png";
import iconUrl from "leaflet/dist/images/marker-icon.png";
import shadowUrl from "leaflet/dist/images/marker-shadow.png";

delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({ iconRetinaUrl, iconUrl, shadowUrl });
