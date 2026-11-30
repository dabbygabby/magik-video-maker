import { Badge } from "@/components/ui/badge";

export type PullLevel = "everyone" | "most" | "niche";
export type IdeaPull = { level: PullLevel; why: string };

export const PULL_LABELS: Record<PullLevel, string> = {
  everyone: "For everyone",
  most: "For most viewers",
  niche: "For a niche",
};

export function pullLabel(level: string): string {
  return PULL_LABELS[level as PullLevel] ?? level;
}

/** Who in the channel's audience wants this idea, with the reason in muted text. */
export function PullBadge({ pull, showWhy = true }: { pull?: IdeaPull | null; showWhy?: boolean }) {
  if (!pull) return null;
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5" title={pull.why}>
      <Badge variant={pull.level === "niche" ? "outline" : "secondary"}>{pullLabel(pull.level)}</Badge>
      {showWhy && pull.why && <span className="text-xs text-muted-foreground">{pull.why}</span>}
    </span>
  );
}

export function RemakeBadge() {
  return <Badge variant="outline" title="One of our own winners, retold in a new world">Remake</Badge>;
}
