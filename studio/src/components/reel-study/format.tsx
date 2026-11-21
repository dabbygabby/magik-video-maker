import Link from "next/link";
import { cn } from "cn";
import { Badge } from "@/components/ui/badge";
import type { StudyClaimResult, StudyEntryRank, StudyEntryStatus, StudyJobStatus } from "@/lib/api/types";

/** Shared labels, number formats and small badges for the Reel study pages (the old page's wording). */

const MINUS = "−";
export const DASH = "—";

export const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** +0.42 / −1.85 / 0.00 for leads (book minus twin). */
export function signed(v: number | null | undefined, digits = 2): string {
  if (!isNum(v)) return DASH;
  const s = Math.abs(v).toFixed(digits);
  if (Number(s) === 0) return s;
  return (v > 0 ? "+" : MINUS) + s;
}

export const fixed = (v: number | null | undefined, digits = 2) => (isNum(v) ? v.toFixed(digits) : DASH);
export const count = (v: number | null | undefined) => (isNum(v) ? v.toLocaleString("en-US") : DASH);
export const text = (v: unknown) => (v == null || v === "" ? DASH : String(v));
export const dateOnly = (v: string | null | undefined) => (v ? v.slice(0, 10) : DASH);
export const percent = (v: number | null | undefined) => (isNum(v) ? `${Math.round(100 * v)}%` : DASH);
export const handle = (c: string | null | undefined) => (c ? `@${c.replace(/^@/, "")}` : DASH);

/** 0:07 for seconds into a reel. */
export function clock(v: number | null | undefined): string {
  if (!isNum(v)) return DASH;
  const s = Math.round(v);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export const span = (t0: number | null | undefined, t1: number | null | undefined) => `${clock(t0)}–${clock(t1)}`;

export const RESULT_LABEL: Record<StudyClaimResult, string> = {
  win: "Win",
  obvious: "Obvious",
  loss: "Loss",
  shared_miss: "Shared miss",
  cannot_tell: "Can't tell",
  not_counted: "Not counted",
};

export const RANK_LABEL: Record<string, string> = {
  core_rule: "Core rule",
  rule: "Rule",
  hypothesis: "Hypothesis",
  bench: "On the bench",
  common_sense: "Common sense",
  technique: "Technique",
  retired: "Retired",
  active: "Active",
};

export const JOB_STATUS_LABEL: Record<StudyJobStatus, string> = {
  ready: "Ready",
  queued: "Queued",
  waiting: "Waiting",
  running: "Playing",
  done: "Done",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const LAYER_LABEL = { job: "The line's job", shape: "Shape and pace", picture: "Picture", topic: "Topic" } as const;

export const FORMAT_OPTIONS: [string, string][] = [
  ["auto", "Let it choose"],
  ["list", "List"],
  ["story", "Story"],
  ["explainer", "Explainer"],
  ["demo", "Demo"],
  ["opinion", "Opinion"],
  ["news", "News"],
  ["skit", "Skit"],
];

type Tone = "good" | "bad" | "plain";
const TONE: Record<Tone, string> = {
  good: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400",
  bad: "bg-destructive/10 text-destructive",
  plain: "",
};

/** The book's lead over the twin, green when ahead and red when behind. */
export function Lead({ value, className }: { value: number | null | undefined; className?: string }) {
  const tone = !isNum(value) ? "" : value > 0.05 ? "text-emerald-600 dark:text-emerald-400" : value < -0.05 ? "text-destructive" : "";
  return <span className={cn("tabular-nums", tone, className)}>{signed(value)}</span>;
}

export function ResultBadge({ result }: { result: StudyClaimResult | string | null | undefined }) {
  if (!result) return <Badge variant="outline">{DASH}</Badge>;
  const tone: Tone = result === "win" ? "good" : result === "loss" ? "bad" : "plain";
  return (
    <Badge variant={tone === "plain" ? "secondary" : "outline"} className={TONE[tone]}>
      {RESULT_LABEL[result as StudyClaimResult] ?? result}
    </Badge>
  );
}

/** A belief's standing: its rank while active, otherwise its status (bench, common sense, technique, retired). */
export function entryState(e: { rank?: StudyEntryRank | null; status?: StudyEntryStatus | null; waiting?: boolean | null }) {
  if (e.status && e.status !== "active") return RANK_LABEL[e.status] ?? e.status;
  const rank = RANK_LABEL[e.rank ?? ""] ?? e.rank ?? DASH;
  return e.waiting ? `${rank} (waiting)` : rank;
}

export function EntryBadge(e: { rank?: StudyEntryRank | null; status?: StudyEntryStatus | null; waiting?: boolean | null }) {
  const proven = e.status === "active" && (e.rank === "rule" || e.rank === "core_rule");
  return (
    <Badge variant={proven ? "default" : e.status === "retired" ? "outline" : "secondary"}>{entryState(e)}</Badge>
  );
}

export function JobStatusBadge({ status }: { status: StudyJobStatus | string | null | undefined }) {
  const s = (status ?? "") as StudyJobStatus;
  const tone: Tone = s === "done" ? "good" : s === "failed" ? "bad" : "plain";
  return (
    <Badge variant={s === "running" ? "default" : tone === "plain" ? "secondary" : "outline"} className={TONE[tone]}>
      {JOB_STATUS_LABEL[s] ?? (status || DASH)}
    </Badge>
  );
}

/** Links to a belief (E10), pattern or number id, a reel or a job inside the Reel study pages. */
export function EntryLink({ id }: { id: string }) {
  if (!/^E\d+$/.test(id)) return <span className="font-mono text-xs">{id}</span>;
  return (
    <Link href={`/reel-study/rulebook/${encodeURIComponent(id)}`} className="font-mono text-xs underline-offset-4 hover:underline">
      {id}
    </Link>
  );
}

export function ReelLink({ id, children }: { id: string; children?: React.ReactNode }) {
  return (
    <Link href={`/reel-study/reels/${encodeURIComponent(id)}`} className="underline-offset-4 hover:underline">
      {children ?? id}
    </Link>
  );
}

export function JobLink({ id, children }: { id: string; children?: React.ReactNode }) {
  return (
    <Link href={`/reel-study/jobs/${encodeURIComponent(id)}`} className="underline-offset-4 hover:underline">
      {children ?? id}
    </Link>
  );
}
