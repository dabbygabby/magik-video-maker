import { LANGUAGES } from "@/features/stories/languages";
import type { KindDimension, KindFilter, RuleKinds } from "@/lib/api/types";

export interface KindOption {
  value: string;
  label: string;
  hint?: string;
  disabled?: boolean;
}

export const FORMATS: KindOption[] = [
  { value: "list", label: "List", hint: "A numbered set of tips or items" },
  { value: "story", label: "Story", hint: "A narrative with characters and turns" },
  { value: "explainer", label: "Explainer", hint: "How or why something works" },
  { value: "demo", label: "Demo", hint: "A product or tool being used" },
  { value: "skit", label: "Skit", hint: "An acted dialogue scene" },
  { value: "opinion", label: "Opinion", hint: "Argues a take" },
  { value: "news", label: "News", hint: "Reports something that happened" },
  { value: "other", label: "Other" },
];

/** ReelGen can only make animated reels today. */
export const PRODUCTIONS: KindOption[] = [
  { value: "animation", label: "Animation" },
  { value: "talking_head", label: "Talking head", disabled: true },
  { value: "voiceover_broll", label: "Voice-over with footage", disabled: true },
  { value: "screen_recording", label: "Screen recording", disabled: true },
  { value: "acted_skit", label: "Acted skit", disabled: true },
  { value: "text_only", label: "Text only", disabled: true },
  { value: "mixed", label: "Mixed", disabled: true },
];

export const WRITERS: KindOption[] = [
  { value: "classic", label: "Classic writer" },
  { value: "room", label: "Writers' room" },
  { value: "template", label: "On a template" },
];

export const GOALS: KindOption[] = [
  { value: "story", label: "Story", hint: "Entertain: a story people watch to the end" },
  { value: "educate", label: "Educate", hint: "Teach one useful thing" },
  { value: "sell", label: "Sell", hint: "Lead to an offer" },
];

export const KIND_DIMENSIONS: { key: KindDimension; title: string; every: string; options: KindOption[] }[] = [
  { key: "format", title: "Format", every: "every format", options: FORMATS },
  { key: "production", title: "Production", every: "every production", options: PRODUCTIONS },
  { key: "language", title: "Language", every: "every language", options: LANGUAGES },
  { key: "genre", title: "Genre", every: "every genre", options: [] },
  { key: "writer", title: "Writer", every: "every writer", options: WRITERS },
  { key: "goal", title: "Goal", every: "every goal", options: GOALS },
];

/** Reel lengths in seconds; the word budget, scenes and length check follow the choice. */
export const AUTO_LENGTH = "auto"; // the select value for "Claude decides" (length_s null)
export const LENGTHS: KindOption[] = [30, 45, 60, 90].map((s) => ({ value: String(s), label: `${s} s` }));
export const LENGTH_OPTIONS: KindOption[] = [{ value: AUTO_LENGTH, label: "Claude decides" }, ...LENGTHS];
export const lengthLabel = (lengthS: number | null, chosen?: number | null) =>
  lengthS != null ? `${lengthS} s` : chosen != null ? `${chosen} s · Claude` : "Claude decides";
/** A select value back to length_s. */
export const lengthFromValue = (value: string) => (value === AUTO_LENGTH ? null : Number(value));

export const DEFAULT_FORMAT = "story";
export const DEFAULT_PRODUCTION = "animation";

const labelIn = (options: KindOption[]) => (value: string) => options.find((o) => o.value === value)?.label ?? value;
export const formatLabel = labelIn(FORMATS);
export const productionLabel = labelIn(PRODUCTIONS);
export const languageOptionLabel = labelIn(LANGUAGES);
export const genreLabel = (value: string) => value.charAt(0).toUpperCase() + value.slice(1);
export const dimensionLabel = (key: KindDimension, value: string) =>
  key === "genre" ? genreLabel(value) : labelIn(KIND_DIMENSIONS.find((d) => d.key === key)?.options ?? [])(value);

/** A rule applies to a kind when, for every dimension, its list is empty or has the chosen value. */
export function appliesTo(kinds: RuleKinds, filter: KindFilter): boolean {
  return KIND_DIMENSIONS.every(({ key }) => {
    const chosen = filter[key];
    const list = kinds[key];
    return !chosen || !list?.length || list.includes(chosen);
  });
}
