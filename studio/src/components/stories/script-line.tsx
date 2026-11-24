import { Pencil } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { ScriptLine } from "@/lib/api/types";
import { cn } from "cn";

/** One subtle, theme-token style per beat. */
const BEAT_STYLES: Record<string, string> = {
  hook: "border-transparent bg-primary text-primary-foreground",
  proof: "border-transparent bg-secondary text-secondary-foreground",
  turn: "border-foreground/40 text-foreground",
  rehook: "border-foreground/40 text-foreground",
  item: "border-transparent bg-accent text-accent-foreground",
  reveal: "border-transparent bg-destructive/10 text-destructive",
  cta: "border-dashed border-foreground/40 text-foreground",
};

export function BeatBadge({ beat }: { beat: string }) {
  if (!beat) return <span className="w-14 shrink-0" />;
  return (
    <Badge variant="outline" className={cn("w-14 shrink-0", BEAT_STYLES[beat])}>
      {beat === "rehook" ? "Re-hook" : beat}
    </Badge>
  );
}

interface Props {
  line: ScriptLine;
  showMore: boolean; // the voice line and picture
  showBefore: boolean; // the old wording, on stories polished before Polish left the flow
  onEdit?: () => void;
}

export function LineRow({ line, showMore, showBefore, onEdit }: Props) {
  const changed = showBefore && line.before && line.before !== line.hinglish;
  return (
    <li className="flex items-start gap-3 py-2">
      <BeatBadge beat={line.beat} />
      <div className="min-w-0 flex-1 space-y-0.5">
        <p className="text-xs text-muted-foreground">{line.speaker}</p>
        {changed && <p className="text-sm text-muted-foreground line-through">{line.before}</p>}
        <p className="text-base leading-snug">{line.hinglish}</p>
        {showMore && (
          <div className="space-y-0.5 pt-1 text-xs text-muted-foreground">
            {line.devanagari && <p lang="hi">{line.devanagari}</p>}
            {line.delivery && <p className="italic">Delivery: {line.delivery}</p>}
            {line.picture && <p>Picture: {line.picture}</p>}
          </div>
        )}
      </div>
      {onEdit && (
        <Button variant="ghost" size="icon-sm" aria-label="Edit this line" onClick={onEdit}>
          <Pencil />
        </Button>
      )}
    </li>
  );
}
