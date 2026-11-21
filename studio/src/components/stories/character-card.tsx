import { Library } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { MediaFrame } from "@/components/library/media-frame";
import { PaletteSwatches } from "@/components/library/palette-swatches";
import { kindConfig } from "@/features/library/kinds";
import type { BibleCharacter } from "@/lib/api/types";
import { ClampedText } from "./clamped-text";

interface Props {
  character: BibleCharacter;
  onSwap: (character: BibleCharacter) => void;
}

export function CharacterCard({ character: c, onSwap }: Props) {
  const aspect = kindConfig("cast").previewAspect;
  return (
    <Card className="gap-3 p-3">
      <MediaFrame src={c.preview} alt={c.name} aspect={aspect}>
        {!c.preview && <span className="text-5xl font-semibold text-muted-foreground/60">{c.name.charAt(0).toUpperCase()}</span>}
      </MediaFrame>
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-medium">{c.name}</span>
          {c.library_id && <Badge variant="secondary">From library</Badge>}
        </div>
        <p className="text-xs text-muted-foreground">{[c.role, c.age && `age ${c.age}`].filter(Boolean).join(" · ")}</p>
        <ClampedText text={[c.look, c.outfit].filter(Boolean).join(" ")} lines={3} className="text-xs text-muted-foreground" />
      </div>
      <PaletteSwatches colors={c.palette} size="sm" />
      <Button variant="outline" size="sm" onClick={() => onSwap(c)}>
        <Library /> Use a library character
      </Button>
    </Card>
  );
}
