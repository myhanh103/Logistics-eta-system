// Ô chọn địa điểm: tìm theo tên/địa chỉ (bấm "Tìm"), hoặc bấm lên bản đồ.
import React, { useState } from "react";
import { Crosshair, Loader2, MapPin, Search, X } from "lucide-react";

import { searchPlaces } from "../services/geocodeApi";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

export default function PlacePicker({ id, label, value, onChange, picking, onTogglePick, markerClassName }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function runSearch() {
    const text = query.trim();
    if (text.length < 3) {
      setError("Nhập ít nhất 3 ký tự.");
      return;
    }
    setLoading(true);
    setError("");
    setResults(null);
    try {
      const data = await searchPlaces(text);
      setResults(data.results || []);
    } catch (e) {
      setError("Không tìm được: " + e.message);
    } finally {
      setLoading(false);
    }
  }

  function choose(place) {
    onChange(place);
    setResults(null);
    setQuery("");
  }

  return (
    <div className="grid gap-2">
      <div className="flex items-center justify-between gap-2">
        <Label htmlFor={id} className="gap-2">
          <span className={cn("size-2.5 rounded-full ring-2 ring-white", markerClassName)} />
          {label}
        </Label>
        <Button
          type="button"
          variant={picking ? "default" : "ghost"}
          size="sm"
          className="h-7 text-xs"
          onClick={onTogglePick}
          aria-pressed={picking}
        >
          <Crosshair />
          {picking ? "Bấm lên bản đồ…" : "Chọn trên bản đồ"}
        </Button>
      </div>

      {value && (
        <div
          className={cn(
            "bg-muted/50 flex items-start gap-2 rounded-md border px-3 py-2",
            picking && "border-primary ring-primary/20 ring-2"
          )}
        >
          <MapPin className="text-muted-foreground mt-0.5 size-4 shrink-0" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium" title={value.display_name || value.name}>
              {value.name}
            </p>
            <p className="text-muted-foreground font-mono text-xs">
              {value.lat.toFixed(5)}, {value.lng.toFixed(5)}
            </p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="size-7"
            aria-label={`Xóa ${label.toLowerCase()}`}
            onClick={() => onChange(null)}
          >
            <X />
          </Button>
        </div>
      )}

      {!value && (
        <div className="flex gap-2">
          <Input
            id={id}
            value={query}
            placeholder="Tên địa điểm hoặc địa chỉ trong TP.HCM"
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                runSearch();
              }
            }}
          />
          <Button type="button" variant="secondary" onClick={runSearch} disabled={loading}>
            {loading ? <Loader2 className="animate-spin" /> : <Search />}
            Tìm
          </Button>
        </div>
      )}

      {error && <p className="text-destructive text-xs">{error}</p>}

      {results && (
        <div className="rounded-md border">
          {results.length === 0 ? (
            <p className="text-muted-foreground px-3 py-2 text-sm">
              Không thấy địa điểm nào trong TP.HCM. Thử tên khác hoặc chọn trên bản đồ.
            </p>
          ) : (
            <ul className="divide-y">
              {results.map((place, index) => (
                <li key={`${place.lat}-${place.lng}-${index}`}>
                  <button
                    type="button"
                    onClick={() => choose(place)}
                    className="hover:bg-accent focus-visible:bg-accent w-full px-3 py-2 text-left outline-none"
                  >
                    <p className="text-sm font-medium">{place.name}</p>
                    <p className="text-muted-foreground line-clamp-1 text-xs">{place.display_name}</p>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <p className="text-muted-foreground border-t px-3 py-1 text-[11px]">
            Dữ liệu địa chỉ © OpenStreetMap contributors
          </p>
        </div>
      )}
    </div>
  );
}
