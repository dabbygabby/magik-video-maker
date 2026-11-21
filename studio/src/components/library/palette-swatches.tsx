import { cn } from "cn";

interface Props {
  colors: string[];
  size: "sm" | "md";
  max?: number;
}

export function PaletteSwatches({ colors, size, max }: Props) {
  const shown = max ? colors.slice(0, max) : colors;
  if (shown.length === 0) return null;
  return (
    <div className={cn("flex flex-wrap", size === "sm" ? "gap-1" : "gap-3")}>
      {shown.map((hex, i) => (
        <div key={`${hex}-${i}`} className="flex flex-col items-center gap-1">
          <span
            title={hex}
            className={cn("rounded-full ring-1 ring-foreground/15", size === "sm" ? "size-3.5" : "size-8")}
            style={{ backgroundColor: hex }}
          />
          {size === "md" && <span className="font-mono text-[10px] text-muted-foreground">{hex}</span>}
        </div>
      ))}
    </div>
  );
}
