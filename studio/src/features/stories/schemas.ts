import { z } from "zod";

export const createStorySchema = z
  .object({
    title: z.string().trim().max(80, "80 characters at most"),
    look: z.string().min(1, "Pick a look"),
    language: z.enum(["hinglish", "english", "hindi"]),
    length: z.number().int().min(15).max(180),
    format: z.string().min(1),
    production: z.string().min(1),
    parts: z.union([z.literal(1), z.literal(3)]),
    sourceKind: z.enum(["transcript", "brief"]),
    transcript: z.string(),
    brief: z.string().trim(),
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

export const BEATS = ["hook", "proof", "turn", "item", "reveal", "cta"] as const;

export const editLineSchema = z.object({
  hinglish: z.string().trim().min(1, "The line can't be empty"),
  devanagari: z.string().trim(),
  delivery: z.string().trim(),
  beat: z.string(),
});
export type EditLineValues = z.infer<typeof editLineSchema>;
