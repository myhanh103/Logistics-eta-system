import { MAP_STYLES } from "@/config/mapConfig";
import { cn } from "@/lib/utils";

export default function MapControls({ activeStyleId, onChangeStyle }) {
  return (
    <div
      className="bg-background/95 flex max-w-full flex-wrap items-center gap-1 rounded-lg border p-1 shadow-sm backdrop-blur"
      role="group"
      aria-label="Chế độ bản đồ OpenGIS"
    >
      {MAP_STYLES.map((style) => {
        const active = style.id === activeStyleId;
        return (
          <button
            key={style.id}
            type="button"
            onClick={() => onChangeStyle(style.id)}
            aria-pressed={active}
            className={cn(
              "rounded-md px-2.5 py-1 text-xs font-medium whitespace-nowrap transition-colors",
              active
                ? "bg-primary text-primary-foreground shadow-xs"
                : "text-muted-foreground hover:bg-muted hover:text-foreground",
            )}
          >
            {style.label}
          </button>
        );
      })}
    </div>
  );
}
