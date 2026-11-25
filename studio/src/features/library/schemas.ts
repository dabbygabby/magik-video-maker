import { z } from "zod";

export const editItemSchema = z.object({
  name: z.string().trim().min(1, "Give it a name").max(40, "40 characters at most"),
  summary: z.string().trim().max(300, "300 characters at most"),
  tags: z.string(), // comma-separated
});
export type EditItemValues = z.infer<typeof editItemSchema>;

export const drawCharacterSchema = z.object({
  name: z.string().trim().min(1, "Give them a name").max(40, "40 characters at most"),
  look: z.string().min(1, "Pick a look"),
  brief: z.string().trim().min(10, "Say a little more about who they are"),
});
export type DrawCharacterValues = z.infer<typeof drawCharacterSchema>;

export const redrawSchema = z.object({
  note: z.string().trim(),
  look: z.string().min(1, "Pick a look"),
});
export type RedrawValues = z.infer<typeof redrawSchema>;

/** An Instagram reel or post URL. */
const REEL_LINK = /^https?:\/\/(www\.)?instagram\.com\/([\w.]+\/)?(reel|reels|p)\/[A-Za-z0-9_-]+/;

export const newLookSchema = z.object({
  name: z.string().trim().min(2, "Give it a name (2–40 characters)").max(40, "40 characters at most"),
  description: z
    .string()
    .trim()
    .min(10, "Say a little more about the look (10 characters at least)")
    .max(3000, "3000 characters at most"),
  links: z
    .string()
    .transform((v) => v.split("\n").map((l) => l.trim()).filter(Boolean))
    .pipe(
      z
        .array(z.string().regex(REEL_LINK, "Each line must be an Instagram reel or post link"))
        .max(3, "3 links at most"),
    ),
});
export type NewLookValues = z.input<typeof newLookSchema>;
export type NewLookParsed = z.output<typeof newLookSchema>;

export const redoLookSchema = z.object({
  note: z.string().trim().min(3, "Say what should change (3 characters at least)").max(1000, "1000 characters at most"),
});
export type RedoLookValues = z.infer<typeof redoLookSchema>;

/** The note for another recreation round is optional. */
export const recreateLookSchema = z.object({ note: z.string().trim().max(1000, "1000 characters at most") });
export type RecreateLookValues = z.infer<typeof recreateLookSchema>;

export const addVoiceSchema = z.object({
  voice_id: z.string().trim().min(1, "Paste the voice ID"),
  text: z.string().trim(),
});
export type AddVoiceValues = z.infer<typeof addVoiceSchema>;

export const voiceSampleSchema = z.object({
  text: z.string().trim().min(1, "Type a line to hear"),
});
export type VoiceSampleValues = z.infer<typeof voiceSampleSchema>;

/** "a, b ,a" -> ["a", "b"] */
export function parseTags(value: string): string[] {
  return [...new Set(value.split(",").map((t) => t.trim()).filter(Boolean))];
}
