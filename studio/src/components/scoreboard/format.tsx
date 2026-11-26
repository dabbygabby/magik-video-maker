import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { Num, Verdict } from "@/features/scoreboard/types";

export const DASH = "—";

export const int = (v: Num | undefined) => (typeof v === "number" ? Math.round(v).toLocaleString("en-US") : DASH);
export const per1k = (v: Num | undefined) => (typeof v === "number" ? v.toFixed(1) : DASH);
export const pct = (v: Num | undefined) => (typeof v === "number" ? `${v.toFixed(1)}%` : DASH);
export const secs = (v: Num | undefined) => (typeof v === "number" ? `${Math.round(v)} s` : DASH);
export const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
export const megabytes = (b: number) => `${(b / 1_048_576).toFixed(b > 10_485_760 ? 0 : 1)} MB`;

export const FORMATS = ["story", "list", "explainer", "demo", "skit", "opinion", "news", "other"];
export const MECHANICS: { value: string; label: string }[] = [
  { value: "none", label: "None" },
  { value: "spot_it", label: "Spot it" },
  { value: "pov_choice", label: "POV choice" },
  { value: "comments_decide", label: "Comments decide" },
  { value: "guess", label: "Guess" },
];

export const youtubeUrl = (id: string) => `https://youtube.com/shorts/${id}`;

/** "6" in muted brackets under or beside a rate. */
export function Counted({ value, count }: { value: Num | undefined; count: Num | undefined }) {
  return (
    <span className="tabular-nums">
      {per1k(value)}
      {typeof count === "number" && <span className="ml-1 text-xs text-muted-foreground">({count})</span>}
    </span>
  );
}

const VERDICTS: Record<string, { label: string; variant: "default" | "secondary" | "outline"; className?: string }> = {
  beats: { label: "Beats the bar", variant: "default", className: "bg-green-600 text-white hover:bg-green-600" },
  maybe: { label: "Above the bar · could be noise", variant: "outline", className: "border-amber-500 text-amber-700 dark:text-amber-400" },
  better: { label: "Better · below the bar", variant: "secondary", className: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300" },
  no: { label: "No better", variant: "secondary", className: "text-muted-foreground" },
  few: { label: "Too few viewers", variant: "outline", className: "text-muted-foreground" },
};

export function VerdictBadge({ verdict }: { verdict: Verdict | undefined }) {
  const v = verdict && VERDICTS[verdict.state];
  if (!verdict || !v) return null;
  return (
    <Tooltip>
      <TooltipTrigger render={<Badge variant={v.variant} className={v.className} />}>{v.label}</TooltipTrigger>
      {verdict.text && <TooltipContent className="max-w-xs">{verdict.text}</TooltipContent>}
    </Tooltip>
  );
}
