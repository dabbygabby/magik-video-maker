import { z } from "zod";
import type { Channel, ChannelCreate, ChannelEnding, Goal, GoalDefaults } from "@/lib/api/types";

export const ID_PATTERN = /^[a-z0-9][a-z0-9-]{1,39}$/;
export const slugify = (name: string) =>
  name.toLowerCase().trim().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40).replace(/-+$/g, "");

export const ENDINGS: { value: ChannelEnding; label: string }[] = [
  { value: "question", label: "Ends on the story's open question" },
  { value: "follow", label: "Follow for Part 2" },
  { value: "reveal", label: "Ends on the reveal" },
];

export const WRITERS = [
  { value: "auto", label: "Automatic (room for one reel)" },
  { value: "room", label: "Writers' room" },
  { value: "classic", label: "Classic writer" },
];

const offer = z.object({
  id: z.string().regex(/^[a-z0-9][a-z0-9-]{0,39}$/, "Lowercase letters, digits and dashes"),
  keyword: z.string().trim().regex(/^[A-Za-z0-9]{2,20}$/, "One word, 2-20 letters or digits"),
  gives: z.string().trim().min(2, "2-80 characters").max(80, "2-80 characters"),
});

const ending = z.enum(["question", "follow", "reveal"]);

export const channelSchema = z.object({
  id: z.string(),
  name: z.string().trim().min(1, "Give the channel a name").max(60, "60 characters at most"),
  language: z.enum(["hinglish", "english", "hindi"]),
  genre: z.string().trim().min(1, "Pick or add a genre"),
  topics: z.array(z.string()).max(12, "12 topics at most"),
  audience: z.string().max(400, "400 characters at most"),
  instagram: z.string().trim(),
  youtube: z.string().trim(),
  look: z.string(), // "" = none
  narrator: z.string(), // "" = none
  format: z.string().min(1),
  production: z.string().min(1),
  parts: z.union([z.literal(1), z.literal(3)]),
  writer: z.enum(["auto", "room", "classic"]),
  length: z.number().int().min(15).max(180).nullable(),
  endIg: ending,
  endYt: ending,
  searchWords: z.array(z.string()),
  seedIg: z.array(z.string()),
  seedYt: z.array(z.string()),
  goal: z.enum(["story", "educate", "sell"]),
  offers: z.array(offer).max(10, "10 offers at most").superRefine((list, ctx) => {
    list.forEach((o, i) => {
      if (list.findIndex((x) => x.id === o.id) !== i) ctx.addIssue({ code: "custom", path: [i, "id"], message: "Already used" });
      if (list.findIndex((x) => x.keyword.toUpperCase() === o.keyword.toUpperCase()) !== i) ctx.addIssue({ code: "custom", path: [i, "keyword"], message: "Already used" });
    });
  }),
  goals: z.custom<Partial<Record<Goal, GoalDefaults>>>(), // a goal left out uses the built-in defaults
  weeklyCap: z.number({ error: "Enter a number" }).int("Whole numbers only").min(0, "0 to 50").max(50, "0 to 50"),
});
export type ChannelValues = z.infer<typeof channelSchema>;

export const emptyChannel = (): ChannelValues => ({
  id: "",
  name: "",
  language: "hinglish",
  genre: "",
  topics: [],
  audience: "",
  instagram: "",
  youtube: "",
  look: "",
  narrator: "",
  format: "story",
  production: "animation",
  parts: 1,
  writer: "auto",
  length: null,
  endIg: "question",
  endYt: "reveal",
  searchWords: [],
  seedIg: [],
  seedYt: [],
  goal: "story",
  offers: [],
  goals: {},
  weeklyCap: 10,
});

export const fromChannel = (c: Channel): ChannelValues => ({
  id: c.id,
  name: c.name,
  language: c.language,
  genre: c.genre,
  topics: c.topics,
  audience: c.audience,
  instagram: c.accounts.instagram,
  youtube: c.accounts.youtube,
  look: c.defaults.look ?? "",
  narrator: c.defaults.narrator ?? "",
  format: c.defaults.format,
  production: c.defaults.production,
  parts: c.defaults.parts,
  writer: c.defaults.writer ?? "auto",
  length: c.defaults.length_s,
  endIg: c.endings.instagram,
  endYt: c.endings.youtube,
  searchWords: c.finder.search_words,
  seedIg: c.finder.seed_instagram,
  seedYt: c.finder.seed_youtube,
  goal: c.defaults.goal ?? "story",
  offers: (c.offers ?? []).map(({ id, keyword, gives }) => ({ id, keyword, gives })),
  goals: c.goals ?? {},
  weeklyCap: c.finder.weekly_cap,
});

export const toChannelInput = (v: ChannelValues): Omit<ChannelCreate, "id"> => ({
  name: v.name.trim(),
  language: v.language,
  genre: v.genre.trim().toLowerCase(),
  topics: v.topics,
  audience: v.audience.trim(),
  accounts: { instagram: v.instagram, youtube: v.youtube },
  defaults: {
    look: v.look || null,
    narrator: v.narrator || null,
    format: v.format,
    production: v.production,
    parts: v.parts,
    writer: v.writer === "auto" ? null : v.writer,
    length_s: v.length,
    goal: v.goal,
  },
  offers: v.offers.map((o) => ({ ...o, keyword: o.keyword.toUpperCase(), gives: o.gives.trim() })),
  goals: v.goals,
  endings: { instagram: v.endIg, youtube: v.endYt },
  finder: { search_words: v.searchWords, seed_instagram: v.seedIg, seed_youtube: v.seedYt, weekly_cap: v.weeklyCap },
});
