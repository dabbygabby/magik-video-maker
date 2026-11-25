import type { StudyReel } from "@/lib/api/types";

/** Types for the genre reel finder (Shortlist page); they mirror the API's channel view and candidate files. */

export type CommentWhy =
  | "own_story"
  | "theory_or_question"
  | "where_from"
  | "tag_or_send"
  | "correction"
  | "part_2"
  | "praise"
  | "other";

export const COMMENT_WHY_LABELS: Record<CommentWhy, string> = {
  own_story: "Their own story",
  theory_or_question: "A theory or a question",
  where_from: "Where they're from",
  tag_or_send: "Tagging or sending to a friend",
  correction: "A correction",
  part_2: "Asking for a part 2",
  praise: "Praise",
  other: "Other",
};

export const COMMENT_WHY_ORDER = Object.keys(COMMENT_WHY_LABELS) as CommentWhy[];

export interface FinderSettings {
  search_words: string[];
  seed_instagram: string[];
  seed_youtube: string[];
  weekly_cap: number;
  [key: string]: unknown;
}

export interface FinderResearch {
  ready: boolean;
  folder: string | null;
  name: string | null;
  why: string;
}

export interface FinderWeek {
  start: string;
  used: number;
  cap: number;
  left: number;
}

export interface FinderRunSummary {
  found: number;
  new: number;
  checked: number;
  kept: number;
  screened_out: number;
  instagram: string;
  seconds: number;
  at: string;
}

export interface FinderRunStatus {
  state: "running" | "done" | "failed";
  pid: number | null;
  started: string;
  ended: string | null;
  stage: string | null;
  progress: { done: number; total: number } | null;
  log: string[];
  summary: FinderRunSummary | null;
  error: string | null;
}

export interface FinderChannel {
  id: string;
  name: string;
  language: string | null;
  genre: string | null;
  production: string | null;
  settings: FinderSettings;
  research: FinderResearch;
  counts: { new: number; approved: number; rejected: number; screened_out: number };
  week: FinderWeek;
  last_run: FinderRunSummary | null;
  run: FinderRunStatus | null;
  updated_at: string | null;
}

export type FinderLook = "animated" | "filmed" | "mixed" | "slides" | "unclear";

export interface FinderCommentsSummary {
  count: number;
  why_counts: Record<CommentWhy, number>;
  summary: string;
}

export interface FinderCandidate {
  id: string;
  platform: "youtube" | "instagram";
  video_id: string;
  url: string;
  title: string;
  creator: string | null;
  creator_name: string | null;
  creator_url: string | null;
  subscribers: number | null;
  thumbnail: string | null;
  frames: string[];
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  duration: number | null;
  posted: string | null;
  age_days: number | null;
  usual_views: number | null;
  usual_n: number | null;
  views_vs_usual: number | null;
  like_rate: number | null;
  comment_rate: number | null;
  share_rate: number | null;
  language: string | null;
  language_code: string | null;
  language_from: string | null;
  look: FinderLook | null;
  narrated: boolean | null;
  genre: string | null;
  fits_channel: "yes" | "partly" | "no" | (string & {}) | null;
  check_why: string | null;
  teaches: string[];
  score: number | null;
  why: string[];
  found_by: string[];
  found_at: string | null;
  checked_at: string | null;
  status: "new" | "approved" | "rejected";
  approved_at: string | null;
  rejected_at: string | null;
  job_id: string | null;
  comments_state: "none" | "fetching" | "done" | "failed";
  comments_summary: FinderCommentsSummary | null;
  thumb_url: string | null;
}

export interface FinderScreenedOut {
  id: string;
  title: string;
  url: string;
  why: string[];
  at: string;
}

export interface FinderCandidates {
  channel: FinderChannel;
  candidates: FinderCandidate[];
  screened_out: FinderScreenedOut[];
}

export interface FinderApproveResult {
  approved: { id: string; job_id: string | null }[];
  skipped: { id: string; why: string }[];
  week: FinderWeek;
}

export interface CommentItem {
  id: string;
  text: string;
  likes: number;
  pinned: boolean;
  by_creator: boolean;
  why: CommentWhy;
}

export interface CommentsFile {
  version: number;
  source: { platform: string; url: string; title: string; views: number | null };
  fetched_at: string;
  sorted_at: string;
  model: string;
  cost_usd: number;
  count: number;
  why_counts: Record<CommentWhy, number>;
  why_share: Record<CommentWhy, number>;
  summary: string;
  asks: string[];
  top: Partial<Record<CommentWhy, string[]>>;
  comments: CommentItem[];
}

export type StudyReelWithGenre = StudyReel & { genre?: string | null };
