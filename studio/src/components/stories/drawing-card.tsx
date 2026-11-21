import { Brush } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { MediaFrame } from "@/components/library/media-frame";
import { PaletteSwatches } from "@/components/library/palette-swatches";
import type { Drawing } from "@/lib/api/types";
import { ClampedText } from "./clamped-text";

/** Frame shape per picture: tall characters, wide lying pose, phone-shaped set angles, square props. */
export function drawingAspect({ ref }: Drawing): string {
  if (ref.kind === "angle") return "aspect-[9/16]";
  if (ref.kind === "prop") return "aspect-square";
  return ref.pose === "lying" ? "aspect-[3/2]" : "aspect-[2/3]";
}

interface Props {
  drawing: Drawing;
  aspect?: string; // defaults to drawingAspect(drawing)
  title?: string;
  subtitle?: string;
  palette?: string[];
  onRedraw?: (drawing: Drawing) => void;
}

/** One picture of the design kit, with its brief and a Redraw button. */
export function DrawingCard({ drawing, aspect = drawingAspect(drawing), title, subtitle, palette, onRedraw }: Props) {
  const { src, label, brief, from_library } = drawing;
  const frame = (
    <MediaFrame src={src} alt={title ?? label} aspect={aspect}>
      {!src && <span className="text-sm text-muted-foreground">Not drawn yet</span>}
    </MediaFrame>
  );
  return (
    <Card className="gap-3 p-3">
      {src ? (
        <a href={src} target="_blank" rel="noreferrer" className="block">
          {frame}
        </a>
      ) : (
        frame
      )}
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-sm font-medium">{title ?? label}</span>
          {from_library && <Badge variant="secondary">From library</Badge>}
        </div>
        {subtitle && <p className="text-xs text-muted-foreground">{subtitle}</p>}
        {brief && <ClampedText text={brief} lines={2} className="text-xs text-muted-foreground" />}
      </div>
      {palette && palette.length > 0 && <PaletteSwatches colors={palette} size="sm" />}
      {onRedraw && (
        <Button variant="outline" size="sm" onClick={() => onRedraw(drawing)}>
          <Brush /> Redraw
        </Button>
      )}
    </Card>
  );
}
