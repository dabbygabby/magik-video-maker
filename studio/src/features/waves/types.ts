import type { IdeaPull } from "@/components/stories/pull-badge";
export type WaveStatus = "reading" | "planning" | "angles" | "writing" | "scripts_ready" | "failed";
export type AngleStatus =
  | "planned" | "created" | "story" | "bible" | "script" | "script_ready" | "approved" | "rejected" | "failed"
  | "making" | "made" | "make_failed";

export interface WaveCounts {
  angles: number;
  ready: number;
  approved: number;
  rejected: number;
  failed: number;
  making?: number;
  made?: number;
}

export interface WaveSummary {
  id: string;
  channel: string;
  topic: string;
  status: string;
  error: string | null;
  made_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  counts: WaveCounts;
}

export interface WaveProof {
  platform: "youtube" | "instagram";
  url: string;
  title: string;
  creator: string;
  views: number | null;
  x_usual: number | null;
  shares: number | null;
  duration: number | null;
}

export interface WaveScriptLine {
  speaker: string;
  beat: string;
  text: string;
}

export interface WaveScript {
  seconds: number | null;
  caption: string;
  lines: WaveScriptLine[];
}

export interface WaveMake {
  status: "waiting" | "running" | "done" | "failed";
  task: string | null;
  node: string | null;
  seconds: number | null;
  error: string | null;
  video: string | null;
}

export interface WaveTemplate {
  id: string | null;
  url: string | null;
  name: string;
  x_usual: number | null;
  views: number | null;
  status: "added" | "existed" | "failed";
  error: string | null;
}

export type AngleScores = { hook: number | null; script: number | null; cta: number | null; picture: number | null };

export type ReadbackScores = Record<string, number>;

export interface WaveAngle {
  n: number;
  kind: "retell" | "new";
  title: string;
  premise: string;
  template: string;
  template_name: string;
  pull?: IdeaPull;
  remake?: boolean;
  opening: "dialogue" | "narration";
  opening_line: string;
  role: string;
  status: string;
  story_id: string | null;
  error: string | null;
  times: Record<string, string>;
  step: { name: string; status: string } | null;
  script: WaveScript | null;
  make?: WaveMake | null;
  scores?: AngleScores | null;
  readback?: ReadbackScores | null;
}

export interface WaveDetail extends WaveSummary {
  drive_task: string | null;
  make_task?: string | null;
  proofs: WaveProof[];
  templates?: WaveTemplate[];
  angles: WaveAngle[];
}

export interface NewWaveBody {
  channel: string;
  topic: string;
  proofs: string[];
}

export const WAVE_STATUS_LABELS: Record<string, string> = {
  reading: "Reading the proof reels",
  planning: "Planning the stories",
  angles: "Planned",
  writing: "Writing the scripts",
  scripts_ready: "Scripts ready",
  failed: "Failed",
};

export const ANGLE_STATUS_LABELS: Record<string, string> = {
  planned: "Planned",
  created: "Writing the story",
  story: "Making the cast",
  bible: "Writing the script",
  script: "Writing the script",
  script_ready: "Script ready",
  approved: "Approved",
  making: "Making the video",
  made: "Video ready",
  make_failed: "Video failed",
  rejected: "Rejected",
  failed: "Failed",
};

/** Status word for an angle; an approved angle in the queue is "Waiting to be made". */
export function angleStatusLabel(a: Pick<WaveAngle, "status" | "make">): string {
  if (a.status === "approved" && a.make?.status === "waiting") return "Waiting to be made";
  return ANGLE_STATUS_LABELS[a.status] ?? a.status;
}

/** True while any angle is queued or being made. */
export function isMaking(angles: Pick<WaveAngle, "status" | "make">[]): boolean {
  return angles.some((a) => a.status === "making" || (a.status === "approved" && a.make?.status === "waiting"));
}
