import { MapContainer, TileLayer, Marker, Polyline, Popup } from "react-leaflet";
import { MapFrame } from "@/components/common";
import "@/lib/leaflet-icons";

export default function MultiStopMap({ depot, stops = [] }) {
  const points = [depot, ...stops].filter(Boolean).map(p => [Number(p.lat), Number(p.lng)]);
  const center = points[0] || [10.7769, 106.7009];
  return <MapFrame><MapContainer center={center} zoom={12} scrollWheelZoom style={{height:"100%",width:"100%"}}>
    <TileLayer attribution='&copy; OpenStreetMap contributors' url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" />
    {depot && <Marker position={[depot.lat,depot.lng]}><Popup>Kho xuất phát</Popup></Marker>}
    {stops.map((s,i)=><Marker key={s.order_id} position={[s.lat,s.lng]}><Popup>{i+1}. {s.order_id}</Popup></Marker>)}
    {points.length > 1 && <Polyline positions={points} pathOptions={{color:"#2563eb",weight:4,dashArray:"7 6"}} />}
  </MapContainer></MapFrame>;
}
