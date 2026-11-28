import { humanize } from "@/lib/format";

const ASK: Record<string, string> = {
  none: "no ask",
  send_text_after: "send line after the end",
  spoken_vote: "spoken vote",
  text_vote: "text vote",
  spoken_follow: "spoken follow",
  spoken_send: "spoken send",
};
const TOLD_BY: Record<string, string> = {
  narrator: "narrator",
  first_person: "first person",
  dialogue: "dialogue",
  text_only: "text only",
};

export const askLabel = (k?: string) => (k ? (ASK[k] ?? humanize(k)) : "");
export const toldByLabel = (k?: string) => (k ? (TOLD_BY[k] ?? humanize(k)) : "");
export const plainLabel = (k?: string) => (k ? humanize(k) : "");

export function compact(n?: number | null): string {
  if (n == null) return "—";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n >= 10_000_000 ? 0 : 1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(n >= 10_000 ? 0 : 1)}K`;
  return String(n);
}

export const ROLE_COLORS: Record<string, string> = {
  hook: "bg-rose-500",
  setup: "bg-slate-400",
  want: "bg-amber-500",
  rules: "bg-violet-500",
  backstory: "bg-stone-400",
  escalation: "bg-orange-500",
  loop: "bg-sky-500",
  climax: "bg-red-600",
  twist: "bg-fuchsia-500",
  ask: "bg-emerald-500",
  end: "bg-zinc-700",
};
