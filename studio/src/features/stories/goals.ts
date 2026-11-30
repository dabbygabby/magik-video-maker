import type { AskChoice, Asks, Channel, Goal, GoalDefaults, Offer, Pace } from "@/lib/api/types";

export const PACES: { value: Pace; label: string; hint: string }[] = [
  { value: "fast", label: "Fast cuts", hint: "A new picture every 1.5-2 s" },
  { value: "measured", label: "Measured", hint: "Shots stay as long as the story needs" },
];
export const PACE_TEMPLATE_HINT = "A story written on a template keeps its template's pace unless you pick Fast here.";

export const paceLabel = (p: Pace) => PACES.find((x) => x.value === p)?.label ?? p;

/** The defaults a goal has when the channel doesn't set them. */
export function builtinGoal(goal: Goal, offers: Offer[]): GoalDefaults {
  if (goal === "story") return { asks: "writer", pace: "measured" };
  if (goal === "educate") return { asks: "writer", pace: "fast" };
  return { asks: offers.length ? [{ kind: "keyword", at: "end", offer: offers[0].id }] : "writer", pace: "fast" };
}

/** What a channel gives a goal: its own row, else the built-in one. */
export function goalDefaults(channel: Channel | undefined, goal: Goal): GoalDefaults {
  return channel?.goals?.[goal] ?? builtinGoal(goal, channel?.offers ?? []);
}

const PLACES = { middle: "in the middle", end: "at the end" } as const;

export function askText(a: AskChoice, offers: Offer[]): string {
  if (a.kind === "send") return `Send ${PLACES[a.at]}`;
  const offer = offers.find((o) => o.id === a.offer);
  const keyword = a.keyword ?? offer?.keyword ?? "keyword";
  return `Comment ${keyword} ${PLACES[a.at]}`;
}

export function asksText(asks: Asks | undefined, offers: Offer[]): string {
  if (asks === undefined || asks === "writer") return "Asks: writer decides";
  if (!asks.length) return "No asks";
  const order = { middle: 0, end: 1 };
  return [...asks].sort((a, b) => order[a.at] - order[b.at]).map((a) => askText(a, offers)).join(" · ");
}

/** What the API takes: stored extras (keyword, gives) are dropped. */
export function toAskChoices(asks: Asks): AskChoice[] | "writer" {
  if (asks === "writer") return "writer";
  return asks.map((a) => ({ kind: a.kind, at: a.at, ...(a.kind === "keyword" ? { offer: a.offer ?? null } : {}) }));
}
