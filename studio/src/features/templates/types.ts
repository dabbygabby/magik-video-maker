export interface TemplateBeat {
  t0: number;
  t1: number;
  role: string;
  shape: string;
  on_screen: string;
}

export interface TemplateUse {
  story: string;
  title: string;
  archived: boolean;
  channel: string | null;
  made_at: string | null;
  posted: boolean;
  post: { channel: string; id: string; title: string } | null;
  posted_at: string | null;
  per_1k: number | null;
  x: number | null;
  state: string | null;
  viewers?: number | null;
  pull?: { level: "everyone" | "most" | "niche"; why: string } | null;
}

export interface TemplateLoop {
  uses: TemplateUse[];
  takes: number;
  posted: number;
  mean_x: number | null;
  rest: { resting: boolean; until: string | null; text: string };
  remake: { own: boolean; due: boolean; from: string | null; text: string };
  available: boolean;
}

export interface TemplateFromPost {
  channel: string;
  post: string;
  story: string | null;
  posted_at: string | null;
  per_1k: number | null;
  usual: number | null;
  x: number | null;
  state: string;
  read_at: string;
}

export interface Template {
  own?: boolean;
  from_post?: TemplateFromPost;
  loop?: TemplateLoop;
  id: string;
  url: string;
  name: string;
  account: string;
  posted?: string | null;
  duration_s: number;
  stats?: { likes?: number | null; comments?: number | null; views?: number | null };
  channels: string[];
  genre?: string;
  language?: string;
  told_by?: string;
  pace_wps?: number;
  sentence_words?: number;
  fragment_share?: number;
  premise?: string;
  hook?: { type?: string; shape?: string; first_picture?: string; card?: string };
  want?: string;
  beats?: TemplateBeat[];
  open_loops?: string[];
  climax?: string;
  ending?: { type?: string; shape?: string };
  ask?: { kind?: string; shape?: string; text?: string };
  on_screen?: { device: string; use: string }[];
  humour?: string;
  look?: string;
  why_it_works?: string[];
  lessons?: string[];
  transcript?: { t: number; speaker?: string; text: string }[];
  made_at?: string;
  read_by?: string;
  notes?: string;
}

export interface TemplatePatch {
  name?: string;
  channels?: string[];
  notes?: string;
}

export interface AddTemplatesResult {
  kind: "templates";
  added: { url: string; id: string | null; name: string | null; ok: boolean; error: string | null }[];
}
