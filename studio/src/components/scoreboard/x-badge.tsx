import { Trophy } from "lucide-react";
import { Badge } from "@/components/ui/badge";

const TITLES: Record<string, string> = {
  above: "high, but it could still be luck",
  few: "too few viewers",
};

/** "6.1x" against the channel's usual; the look follows how far above it a post is. */
export function XBadge({ state, x, text }: { state: string | null | undefined; x: number | null | undefined; text?: string }) {
  const s = state ?? "few";
  if (x === null || x === undefined || s === "few") {
    return <span title={text || TITLES.few} className="text-muted-foreground">–</span>;
  }
  const label = `${x.toFixed(1)}x`;
  const title = text || TITLES[s];
  if (s === "winner") {
    return (
      <Badge title={title} className="gap-1 tabular-nums">
        <Trophy className="size-3" /> {label}
      </Badge>
    );
  }
  if (s === "above") return <Badge title={title} variant="outline" className="tabular-nums">{label}</Badge>;
  if (s === "usual") return <Badge title={title} variant="secondary" className="tabular-nums">{label}</Badge>;
  return <Badge title={title} variant="secondary" className="tabular-nums text-muted-foreground">{label}</Badge>;
}
