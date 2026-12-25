import { Suspense, lazy, useMemo, useState } from "react";
import { Loader2 } from "lucide-react";

import { describePoint } from "./placesApi";
import PlaceSearch from "./PlaceSearch";
import { Button } from "@/shared/ui/button";

const OpenGisMap = lazy(() => import("@/shared/map/OpenGisMap"));

export default function MapPicker({ initial, onConfirm, onCancel }) {
  const [place, setPlace] = useState(initial || null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [focus, setFocus] = useState(initial || null);
  const fitPoints = useMemo(() => (focus ? [focus] : []), [focus]);

  const pick = async ({ lat, lng }) => {
    setPlace({ lat, lng, name: "Đang tra tên…", ok: true });
    setBusy(true);
    setError("");
    try {
      setPlace(await describePoint(lat, lng));
    } catch (e) {
      setPlace({ lat, lng, name: "Điểm đã chọn", ok: true });
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="bg-background text-foreground flex h-full flex-col">
      <div className="flex gap-2 border-b p-3">
        <PlaceSearch
          id="map-picker-search"
          className="flex-1"
          text={text}
          onText={setText}
          placeholder="Tìm đường, địa danh, phường"
          onSelect={(p) => {
            setText(p.name);
            setPlace({ ...p, ok: true });
            setFocus(p);
          }}
        />
        <Button type="button" variant="outline" onClick={onCancel}>
          Đóng
        </Button>
      </div>
      <div className="relative min-h-0 flex-1">
        <Suspense
          fallback={
            <p className="text-muted-foreground flex h-full items-center justify-center gap-2 text-sm">
              <Loader2 className="size-4 animate-spin" /> Đang mở bản đồ…
            </p>
          }
        >
          <OpenGisMap destination={place} fitPoints={fitPoints} onMapClick={pick} />
        </Suspense>
      </div>
      <div className="flex flex-wrap items-center gap-3 border-t p-3">
        <p className="min-w-0 flex-1 text-sm" aria-live="polite">
          {place ? <strong>{place.name}</strong> : "Bấm vào bản đồ để đặt điểm."}
          {place?.exact === false && (
            <span className="text-muted-foreground block text-xs">
              Đây mới là giữa phường. Bấm vào đúng nơi trên bản đồ.
            </span>
          )}
          {place && !place.ok && <span className="text-destructive block text-xs">{place.message}</span>}
          {error && <span className="text-destructive block text-xs">{error}</span>}
        </p>
        <Button type="button" disabled={!place || busy || !place.ok} onClick={() => onConfirm(place)}>
          Chọn vị trí này
        </Button>
      </div>
    </div>
  );
}
