import { z } from "zod";
import type { Asks } from "@/lib/api/types";

export const NEW_CAST = "new";
export const NO_CHANNEL = "none";
export const AUTO_TEMPLATE = "auto";

export const createStorySchema = z
  .object({
    channel: z.string(), // NO_CHANNEL = none; else a channel id
    title: z.string().trim().max(80, "80 characters at most"),
    look: z.string().min(1, "Pick a look"),
    castFrom: z.string(), // NEW_CAST = a new cast; else a story id
    language: z.enum(["hinglish", "english", "hindi"]),
    length: z.number().int().min(15).max(180).nullable(), // null = Claude decides
    format: z.string().min(1),
    mechanic: z.enum(["none", "spot_it", "pov_choice", "comments_decide", "guess"]),
    production: z.string().min(1),
    goal: z.enum(["story", "educate", "sell"]),
    asks: z.custom<Asks>(),
    pace: z.enum(["default", "fast", "measured"]), // "default" = the goal's own
    parts: z.union([z.literal(1), z.literal(3)]),
    sourceKind: z.enum(["transcript", "brief"]),
    transcript: z.string(),
    brief: z.string().trim(),
    telling: z.string().max(4000, "4000 characters at most"),
    fromTemplates: z.boolean(),
    template: z.string(), // AUTO_TEMPLATE = Claude picks 3; else a template id
  })
  .superRefine((v, ctx) => {
    if (v.sourceKind === "transcript" && !v.transcript) {
      ctx.addIssue({ code: "custom", path: ["transcript"], message: "Choose or upload a transcript" });
    }
    if (v.sourceKind === "brief" && v.brief.length < 40) {
      ctx.addIssue({ code: "custom", path: ["brief"], message: "Write at least 40 characters so there is a story to tell" });
    }
  });
export type CreateStoryValues = z.infer<typeof createStorySchema>;

export const redoSchema = z.object({
  note: z.string().trim().max(2000, "2000 characters at most"),
});
export type RedoValues = z.infer<typeof redoSchema>;

export const BEATS = ["hook", "proof", "turn", "rehook", "item", "reveal", "cta"] as const;

export const editHookSchema = z.object({
  opening: z.array(z.object({ hinglish: z.string().trim().min(1, "The line can't be empty"), devanagari: z.string().trim() })).min(1),
  hook_text: z.string().trim().min(1, "The card can't be empty"),
});
export type EditHookValues = z.infer<typeof editHookSchema>;

export const editLineSchema = z.object({
  hinglish: z.string().trim().min(1, "The line can't be empty"),
  devanagari: z.string().trim(),
  delivery: z.string().trim(),
  beat: z.string(),
});
export type EditLineValues = z.infer<typeof editLineSchema>;
