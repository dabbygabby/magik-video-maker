import type { NumberRow, PlaybookItem, PlaybookKind, PlaybookMark } from "@/lib/api/types";

export const KIND_ORDER: { kind: PlaybookKind; heading: string }[] = [
  { kind: "proven", heading: "Proven rules" },
  { kind: "pattern", heading: "Patterns" },
  { kind: "confirmed", heading: "Confirmed by the game" },
  { kind: "number", heading: "Numbers" },
  { kind: "technique", heading: "Techniques (ideas, not rules)" },
  { kind: "hypothesis", heading: "Being tested" },
];

export const MARK_LABEL: Record<PlaybookMark, string> = {
  fits: "Fits our reels",
  covered: "Already in our rules",
  not_applicable: "Doesn't apply",
  clashes: "Clashes with our rules",
};

const NOT_MARKED = "none";
export { NOT_MARKED };

function value(v: number, unit: string | null | undefined): string {
  if (unit === "%") return `${Math.round(100 * v)}%`;
  if (unit === "s") return `${v} s`;
  return unit ? `${v} ${unit}` : String(v);
}

export function formatRow(row: NumberRow, unit: string | null | undefined): string {
  return `median ${value(row.median, unit)} (middle half ${value(row.low, unit)} to ${value(row.high, unit)})`;
}

/** "english: 6 s (4 s to 10 s)" for each language that has numbers. */
export function formatByLanguage(item: PlaybookItem): string[] {
  return Object.entries(item.by_language ?? {}).map(
    ([lang, row]) => `${lang}: ${value(row.median, item.unit)} (${value(row.low, item.unit)} to ${value(row.high, item.unit)})`,
  );
}
