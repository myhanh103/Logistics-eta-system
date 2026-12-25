import { useEffect, useRef, useState } from "react";
import { Map as MapIcon } from "lucide-react";

import MapPicker from "./MapPicker";
import PlaceSearch from "./PlaceSearch";
import { Button } from "@/shared/ui/button";
import { Label } from "@/shared/ui/label";

function PickerDialog({ initial, onConfirm, onClose }) {
  const ref = useRef(null);
  useEffect(() => ref.current.showModal(), []);
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      aria-label="Chọn vị trí trên bản đồ"
      className="m-auto h-[min(42rem,calc(100dvh-2rem))] w-[min(56rem,calc(100%-2rem))] max-w-none overflow-hidden rounded-xl border p-0 shadow-lg backdrop:bg-black/50"
    >
      <MapPicker initial={initial} onConfirm={onConfirm} onCancel={onClose} />
    </dialog>
  );
}

export default function LocationField({ id, label, value, onChange, placeholder = "Gõ tên đường, địa danh, phường" }) {
  const [draft, setDraft] = useState(null);
  const [open, setOpen] = useState(false);
  const set = (place) => {
    setDraft(null);
    onChange(place);
  };
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id} className="text-xs font-medium">
        {label}
      </Label>
      <div className="flex gap-2">
        <PlaceSearch
          id={id}
          className="flex-1"
          text={draft ?? value?.name ?? ""}
          placeholder={placeholder}
          onText={(t) => {
            setDraft(t);
            if (value) onChange(null);
          }}
          onSelect={set}
        />
        <Button type="button" variant="outline" onClick={() => setOpen(true)}>
          <MapIcon className="size-4" /> Bản đồ
        </Button>
      </div>
      {value?.exact === false && (
        <p className="text-muted-foreground text-xs">Đây mới là giữa phường. Mở bản đồ để chọn đúng nơi.</p>
      )}
      {draft && !value && <p className="text-muted-foreground text-xs">Chọn một gợi ý hoặc mở bản đồ để đặt vị trí.</p>}
      {open && (
        <PickerDialog
          initial={value}
          onClose={() => setOpen(false)}
          onConfirm={(p) => {
            set(p);
            setOpen(false);
          }}
        />
      )}
    </div>
  );
}
