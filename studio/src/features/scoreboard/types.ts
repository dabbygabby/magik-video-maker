import type { Task } from "@/lib/api/types";

export type { Task };
export type Num = number | null;

export interface ScoreChannel {
  id: string;
  name: string;
  genre: string | null;
  instagram: string | null;
  youtube_channel_id: string | null;
  youtube_browser: "chrome" | "edge" | null;
  posts: number;
  last_ig_read: string | null;
  last_yt_read: string | null;
}

export interface Counts {
  sends: Num;
  comments: Num;
  saves: Num;
  reposts: Num;
  follows: Num;
  profile_visits?: Num;
}

export interface Baseline {
  reels: number;
  viewers: number;
  posts: string[];
  counts: Counts;
  per_1k: Counts;
}

export interface BarTargets {
  sends: Num;
  comments: Num;
  saves: Num;
  reposts: Num;
}

export interface Bar {
  set_at: string | null;
  multiple: number;
  floor_per_1k: number;
  baseline: Baseline | null;
  live_baseline: Baseline | null;
  targets: BarTargets;
}

export interface ScoreSettings {
  channel: string;
  instagram: { handle: string | null };
  youtube: { channel_id: string | null; browser: "chrome" | "edge" | null };
  test: { started: string | null };
  bar: { set_at: string | null; multiple: number; floor_per_1k: number; baseline: Baseline | null };
}

export interface GlobalSettings {
  watch_folder: string;
  pattern: string;
  vision_model: string;
  check_model: string;
}

export interface Check {
  what: string;
  ok: boolean;
  detail: string;
  /** failed, but read twice the same: Instagram's own numbers disagree (not a reading problem) */
  instagram?: boolean;
}

export interface Conflict {
  field: string;
  values: [number | string, number][];
  kept: number | string | null;
}

export interface IgNow {
  read_id: string;
  recorded_at: string;
  key: string;
  views: Num;
  viewers: Num;
  avg_watch_s: Num;
  length_s: Num;
  watched_pct: Num;
  skip_pct: Num;
  skip_label: "lower" | "higher" | "typical" | null;
  end_pct: Num;
  end_t: Num;
  likes: Num;
  comments: Num;
  shares: Num;
  saves: Num;
  reposts: Num;
  follows: Num;
  profile_visits: Num;
  followers_pct: Num;
  per_1k: {
    sends: Num;
    comments: Num;
    saves: Num;
    reposts: Num;
    likes: Num;
    follows: Num;
    profile_visits: Num;
  };
  follow_per_visit: Num;
  curve: [number, number][];
  cover_url: string | null;
  checks_failed: number;
  checks: Check[];
  conflicts: Conflict[];
  sources: Record<string, number>;
  age: Record<string, number>;
}

export interface YtNow {
  read_id: string;
  read_at: string;
  views: Num;
  engaged_views: Num;
  stayed_pct: Num;
  avg_view_s: Num;
  avg_pct: Num;
  likes: Num;
  comments: Num;
  shares: Num;
  subs: Num;
  end_pct: Num;
  per_1k: { shares: Num; comments: Num; likes: Num; subs: Num };
  curve: number[] | null;
}

export interface IgHistoryRow {
  read_id: string;
  recorded_at: string;
  views: Num;
  viewers: Num;
  shares: Num;
  comments: Num;
  saves: Num;
  reposts: Num;
  follows: Num;
  skip_pct: Num;
}

export interface YtHistoryRow {
  read_id: string;
  read_at: string;
  views: Num;
  shares: Num;
  comments: Num;
  likes: Num;
  stayed_pct: Num;
}

export type LoopState = "few" | "below" | "usual" | "above" | "winner";

export interface PostLoop {
  viewers: number;
  sends: Num;
  per_1k: Num;
  low: Num;
  usual: number;
  usual_posts: number;
  x: Num;
  state: LoopState;
  text: string;
  own_template: string | null;
  link: string | null;
}

export interface ChannelUsual {
  per_1k: number;
  median: Num;
  posts: number;
  remake_min_x: number;
  min_viewers: number;
}

export interface BoardPost {
  id: string;
  title: string;
  notes: string;
  story: { id: string; title: string } | null;
  /** what the story's part 1 was posted with (the writers' room writes both) */
  caption?: string;
  pinned_comment?: string;
  job: string | null;
  format: string;
  mechanic: string;
  format_from: "post" | "story" | "default";
  group: string;
  group_label: string;
  before_test: boolean;
  /** What the creator saved: null means decided by date (or from the story). */
  before_test_set?: boolean | null;
  posted_at: string | null;
  instagram: { url: string | null; code: string | null; covers: string[]; length_s: Num };
  youtube_id: string | null;
  ig: IgNow | null;
  yt: YtNow | null;
  ig_history: IgHistoryRow[];
  yt_history: YtHistoryRow[];
  loop: PostLoop;
}

export type VerdictState = "beats" | "maybe" | "better" | "no" | "few" | "no_bar" | "baseline";

export interface Verdict {
  state: VerdictState;
  rate: Num;
  low: Num;
  target: Num;
  baseline: Num;
  text: string;
}

export interface FormatRow {
  key: string;
  label: string;
  before_test: boolean;
  reels: number;
  posts: string[];
  viewers: number;
  counts: Counts;
  per_1k: Counts;
  skip_pct: Num;
  end_pct: Num;
  avg_watch_s: Num;
  watched_pct: Num;
  yt: { videos: number; views: number; stayed_pct: Num; shares_per_1k: Num };
  verdicts: { sends: Verdict; comments: Verdict; saves: Verdict; reposts: Verdict };
}

export interface YtVideo {
  id: string;
  title: string;
  published_at: string | null;
  length_s: Num;
  views: Num;
  post: string | null;
}

export interface IgReadRow {
  id: string;
  recorded_at: string;
  read_at: string;
  via: string;
  source: { name: string; path: string | null; size: number | null; duration_s: number | null } | null;
  reels: number;
  failed_checks: number;
  unlinked: number;
}

export interface YtReadRow {
  id: string;
  read_at: string;
  via: string;
  videos: number;
}

export interface StoryRef {
  id: string;
  title: string;
  format: string;
  mechanic: string;
}

export interface Board {
  channel: ScoreChannel;
  settings: ScoreSettings;
  bar: Bar;
  usual: ChannelUsual;
  posts: BoardPost[];
  formats: FormatRow[];
  youtube_videos: YtVideo[];
  reads: { instagram: IgReadRow[]; youtube: YtReadRow[] };
  stories: StoryRef[];
  pull: {
    levels: Array<{ level: "everyone" | "most" | "niche"; takes: number; mean_x: number | null; median_x: number | null }>;
    graded: Array<{ story: string; title: string; post: string; level: "everyone" | "most" | "niche"; why: string; x: number; state: string }>;
    waiting: number;
    after_days: number;
  } | null;
}

export interface IgReel {
  key: string;
  post: string | null;
  cover: string | null;
  caption: string | null;
  cover_frame: string | null;
  length_s: Num;
  views: Num;
  viewers: Num;
  shares: Num;
  comments: Num;
  saves: Num;
  reposts: Num;
}

export interface IgRead {
  id: string;
  channel: string;
  via: string;
  source: IgReadRow["source"];
  recorded_at: string;
  read_at: string;
  account: string | null;
  notes: string;
  reels: IgReel[];
}

export type RecordingStatus = "new" | "reading" | "read" | "failed" | "ignored";

export interface RecordingFile {
  name: string;
  path: string;
  size: number;
  mtime: number;
  recorded_at: string | null;
  source: "folder" | "upload";
  status: RecordingStatus;
  read: string | null;
  error: string | null;
  task: string | null;
}

export interface RecordingsView {
  folder: string;
  pattern: string;
  exists: boolean;
  /** why the folder couldn't be listed (e.g. macOS hasn't allowed the studio into ~/Downloads yet) */
  error?: string | null;
  files: RecordingFile[];
}

export interface SnippetView {
  js: string;
  bookmarklet: string;
  version: number;
}

/** A post as sent to the server. On update send only what changed; null clears. */
export interface PostInput {
  title?: string;
  story?: string | null;
  job?: string | null;
  format?: string | null;
  mechanic?: string | null;
  before_test?: boolean | null;
  posted_at?: string | null;
  instagram?: { url: string | null };
  youtube?: { id: string | null };
  notes?: string;
}

export interface ScoreSettingsPatch {
  instagram?: { handle?: string | null };
  youtube?: { channel_id?: string | null; browser?: "chrome" | "edge" | null };
  test?: { started?: string | null };
  bar?: { multiple?: number; floor_per_1k?: number };
}

export interface StoryPost {
  channel: string;
  id: string;
  title: string;
  story: string | null;
  posted_at: string | null;
  instagram: { url: string | null; code: string | null; covers: string[]; length_s: number | null };
  youtube: { id: string | null };
  notes: string;
}

export interface StoryPostCandidate {
  channel: string;
  id: string;
  title: string | null;
  posted_at: string | null;
  story: string | null;
  score: number;
  instagram_url: string | null;
  youtube_id: string | null;
}

export interface StoryPostsView {
  story: { id: string; title: string; channel: string | null; archived: boolean; template: string | null };
  posts: StoryPost[];
  candidates: StoryPostCandidate[];
  channels: Array<{ id: string; name: string }>;
}

export interface MarkPostedBody {
  channel?: string | null;
  post?: string | null;
  instagram_url?: string | null;
  youtube?: string | null;
  posted_at?: string | null;
}
