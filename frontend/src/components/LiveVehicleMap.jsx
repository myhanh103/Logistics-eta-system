import { MapContainer, TileLayer, Marker, CircleMarker, Popup } from "react-leaflet";
import { MapFrame } from "@/components/common";
import "@/lib/leaflet-icons";
export default function LiveVehicleMap({ location, nextStop }) {
  const center = location ? [location.lat, location.lng] : [10.776,106.706];
  return <MapFrame><MapContainer center={center} zoom={14} scrollWheelZoom style={{height:"100%",width:"100%"}}>
    <TileLayer attribution='&copy; OpenStreetMap contributors' url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" />
    {location && <Marker position={[location.lat,location.lng]}><Popup>Vị trí xe gần nhất</Popup></Marker>}
    {nextStop && <CircleMarker center={[nextStop.lat,nextStop.lng]} radius={9}><Popup>Điểm giao tiếp theo</Popup></CircleMarker>}
  </MapContainer></MapFrame>;
}
