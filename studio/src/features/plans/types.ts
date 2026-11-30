import type { StoryMechanic } from "@/lib/api/types";
import type { IdeaPull } from "@/components/stories/pull-badge";

export interface IdeaFirst {
  broke: string;
  covered_by: number;
  rivals: string;
  why: string;
  score?: number;
}

export type IdeaStatus = "proposed" | "approved" | "rejected";
export type SourceKind = "study" | "creator_source" | "viewer" | "web";

export interface PlanIdea {
  n: number;
  day: number;
  title: string;
  premise: string;
  format: string;
  mechanic: StoryMechanic;
  hook_line: string;
  twist: string;
  end_question: string;
  send_to: string;
  source_kind: SourceKind;
  source_ref: string;
  brief: string;
  why: string;
  pull?: IdeaPull;
  remake?: boolean;
  first?: IdeaFirst;
  status: IdeaStatus;
  story_id: string | null;
}

export interface PlanMix {
  key: string;
  label: string;
  count: number;
}

export interface WeekPlan {
  channel: string;
  week: string;
  made_at: string;
  model: string;
  ideas: PlanIdea[];
  mix: PlanMix[];
}

export interface PlanList {
  this_week: string;
  plans: WeekPlan[];
}

export interface IdeaEdits {
  title?: string;
  brief?: string;
  format?: string;
  mechanic?: StoryMechanic;
}

export interface ViewerStory {
  n: number;
  text: string;
  added_at: string;
  used: boolean;
  used_in?: string;
}

export const FORMAT_OPTIONS = ["story", "list", "explainer", "demo", "skit", "opinion", "news", "other"] as const;
export const SOURCE_LABELS: Record<SourceKind, string> = {
  study: "Reel study",
  creator_source: "Your source",
  viewer: "Viewer's story",
  web: "Web research",
};
export const DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
