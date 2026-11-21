import type { StoryLanguage } from "@/lib/api/types";

export const LANGUAGES: { value: StoryLanguage; label: string; hint: string }[] = [
  { value: "hinglish", label: "Hinglish", hint: "Roman captions, Hindi voice (as before)" },
  { value: "english", label: "English", hint: "English captions and voice" },
  { value: "hindi", label: "Hindi", hint: "Devanagari captions and voice" },
];

export function languageLabel(language: StoryLanguage): string {
  return LANGUAGES.find((l) => l.value === language)?.label ?? language;
}

/** What to call a script line's two text fields (`hinglish`, `devanagari`) for this story's language. */
export function lineLabels(language: StoryLanguage): { captions: string; voice: string } {
  if (language === "english") return { captions: "Line (captions)", voice: "Line read by the voice" };
  if (language === "hindi") return { captions: "Line (captions, Devanagari)", voice: "Line read by the voice" };
  return { captions: "Hinglish (captions)", voice: "Devanagari (voice)" };
}
