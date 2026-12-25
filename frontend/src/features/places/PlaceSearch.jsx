import { useEffect, useRef, useState } from "react";
import { Loader2, MapPin } from "lucide-react";

import { suggestPlaces } from "./placesApi";
import { Input } from "@/shared/ui/input";
import { cn } from "@/shared/utils";

const WAIT_MS = 350;

export default function PlaceSearch({ id, text, onText, onSelect, placeholder, className }) {
  const [state, setState] = useState({ items: [], open: false, loading: false, note: "" });
  const [active, setActive] = useState(-1);
  const timer = useRef(null);
  const latest = useRef(0);
  useEffect(() => () => clearTimeout(timer.current), []);

  const type = (value) => {
    onText(value);
    clearTimeout(timer.current);
    const turn = ++latest.current;
    setActive(-1);
    if (value.trim().length < 2) {
      setState({ items: [], open: false, loading: false, note: "" });
      return;
    }
    setState((s) => ({ ...s, loading: true }));
    timer.current = setTimeout(async () => {
      let next;
      try {
        const { results, online } = await suggestPlaces(value.trim());
        const note = !online
          ? "Chưa tra được tên đường, chỉ gợi ý phường. Hãy chỉnh lại trên bản đồ."
          : results.length
            ? ""
            : "Không thấy nơi nào. Thử ghi tên đường và phường, hoặc chọn trên bản đồ.";
        next = { items: results, open: true, loading: false, note };
      } catch (e) {
        next = { items: [], open: true, loading: false, note: e.message };
      }
      if (turn === latest.current) setState(next);
    }, WAIT_MS);
  };

  const close = () => setState((s) => ({ ...s, open: false }));
  const choose = (place) => {
    clearTimeout(timer.current);
    latest.current += 1;
    setState({ items: [], open: false, loading: false, note: "" });
    onSelect(place);
  };
  const onKeyDown = (e) => {
    if (e.key === "Escape" && state.open) {
      e.preventDefault();
      close();
    } else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && state.items.length) {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      setState((s) => ({ ...s, open: true }));
      setActive((i) => (i + step + state.items.length) % state.items.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      const pick = state.items[Math.max(active, 0)];
      if (state.open && pick) choose(pick);
    }
  };

  return (
    <div className={cn("relative", className)} onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && close()}>
      <Input
        id={id}
        role="combobox"
        aria-expanded={state.open}
        aria-controls={`${id}-list`}
        aria-activedescendant={active >= 0 ? `${id}-${active}` : undefined}
        aria-autocomplete="list"
        autoComplete="off"
        value={text}
        placeholder={placeholder}
        onChange={(e) => type(e.target.value)}
        onKeyDown={onKeyDown}
      />
      {state.loading && (
        <Loader2 className="text-muted-foreground absolute top-2.5 right-2.5 size-4 animate-spin" aria-hidden="true" />
      )}
      {state.open && (
        <div className="bg-popover text-popover-foreground absolute z-50 mt-1 w-full min-w-64 overflow-hidden rounded-lg border shadow-lg">
          <ul id={`${id}-list`} role="listbox" aria-label="Gợi ý địa điểm" className="max-h-72 overflow-y-auto">
            {state.items.map((p, i) => (
              <li
                key={`${p.name}-${p.lat}-${p.lng}`}
                id={`${id}-${i}`}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => choose(p)}
                className={cn("hover:bg-accent flex cursor-pointer gap-2 px-3 py-2", i === active && "bg-accent")}
              >
                <MapPin className="text-muted-foreground mt-0.5 size-4 shrink-0" aria-hidden="true" />
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{p.name}</span>
                  <span className="text-muted-foreground block text-xs">{p.detail}</span>
                </span>
              </li>
            ))}
          </ul>
          {state.note && (
            <p role="status" className="text-muted-foreground px-3 py-2 text-xs">
              {state.note}
            </p>
          )}
          <p className="text-muted-foreground border-t px-3 py-1 text-[11px]">© OpenStreetMap contributors</p>
        </div>
      )}
    </div>
  );
}
