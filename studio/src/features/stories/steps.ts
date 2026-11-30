import { BookOpen, ListTree, Circle, CircleCheck, CircleDot, CircleX, Clapperboard, FileText, History, Film, Gauge, LayoutPanelTop, Megaphone, Mic, Mountain, Users, Volume2, type LucideIcon } from "lucide-react";
import type { StepName, StepStatus, Story, StorySummary } from "@/lib/api/types";

export interface StepConfig {
  name: StepName;
  label: string;
  description: string; // one line under the heading
  willDo: string; // what running it does (shown before it has run)
  redo: string; // what running it again replaces (shown in the redo dialog)
  setup?: string; // the step needs choices before it runs: "approve and continue" opens it instead of running it
  optional?: boolean; // can be skipped
  icon: LucideIcon;
}

export const STEPS: StepConfig[] = [
  {
    name: "source",
    label: "Source",
    description: "The transcript or brief the story is made from.",
    willDo: "Reads your transcript or brief and prepares it for the story bible.",
    redo: "",
    icon: FileText,
  },
  {
    name: "bible",
    label: "Story bible",
    description: "The cast, places and mood every part is written against.",
    willDo: "Invents the characters and places from your source, so every part of the series looks the same.",
    redo: "Without a note you get a fresh bible, and the library characters you swapped in are replaced.",
    icon: BookOpen,
  },
  {
    name: "outline",
    label: "Outline",
    description: "Three ways the story could go; you pick one before the script is written.",
    willDo: "Reads your brief and writes three different outlines (who, what they want, what goes wrong, the turns and the payoff). You choose one, or edit it.",
    redo: "Three new outlines replace these, and the one you chose is lost.",
    icon: ListTree,
  },
  {
    name: "script",
    label: "Script",
    description: "The spoken story, scene by scene, split into parts.",
    willDo: "Writes each part as scenes and lines in spoken Hinglish, with a turn every few seconds.",
    redo: "Without a note you get a fresh script, and your line edits on this step are replaced.",
    icon: Clapperboard,
  },
  {
    name: "hooks",
    label: "Hooks and CTA",
    description: "The opening card that stops the scroll and the closing ask.",
    willDo: "Writes a hook card and a call to action for every part, and checks that what they claim is spoken.",
    redo: "Hooks are rewritten on the approved script, so your line edits on this step are replaced.",
    icon: Megaphone,
  },
  {
    name: "retention",
    label: "Retention check",
    description: "Each part checked against what kept your viewers watching, before anything is drawn or voiced.",
    willDo: "Checks every part against your retention rules on estimated timing (proof by 4.5 s, no backstory before 15 s, 30–36 s long…) and suggests line rewrites. Applying them only edits the script (drawings are kept).",
    redo: "The checks run again on the current script; new suggestions replace the old ones.",
    optional: true,
    icon: Gauge,
  },
  {
    name: "cast",
    label: "Cast drawings",
    description: "Every character drawn in the story’s look, rigged to animate.",
    willDo: "Draws each character in the story’s look, or brings in the drawings of the library characters you chose.",
    redo: "Without a note only missing drawings are made; with a note every character not taken from the library is redrawn.",
    icon: Users,
  },
  {
    name: "kit",
    label: "Sets and props",
    description: "A set for every place, the props the script needs, and extra poses and views.",
    willDo: "Plans what the script’s pictures need, then draws each place’s set, the props, and the extra poses and views.",
    redo: "Claude plans again; only pictures whose brief changed are redrawn. Without a note the plan starts fresh.",
    icon: Mountain,
  },
  {
    name: "storyboard",
    label: "Storyboard",
    description: "Every part as a shot list: where each shot happens, who is in it, where they stand and how the camera moves.",
    willDo: "Plans every part shot by shot from the script, the cast and the sets (the same plan the animation follows). Line times are estimated until the voice exists; Voices re-times every shot to it.",
    redo: "Every part is planned again; with a note, the planner keeps what your note doesn’t change.",
    icon: LayoutPanelTop,
  },
  {
    name: "voices",
    label: "Voices",
    description: "Who speaks in which voice, and every part narrated scene by scene.",
    willDo: "Narrates every part scene by scene in the voices you chose (ElevenLabs, or Chatterbox on this computer for its free voices; the narrator reads anyone without a voice), then re-times the storyboard to the real voice.",
    redo: "Every part is voiced again; scenes whose text, voice and direction didn’t change come back from the cache.",
    setup: "choose who speaks in which voice, then run it",
    icon: Mic,
  },
  {
    name: "sound",
    label: "Sound",
    description: "A music bed, ambience, sound effects and turn hits, mixed under the voice.",
    willDo: "Plans the hits and music, finds three Freesound options for every sound, picks the best of each and mixes every part.",
    redo: "Claude plans the hits and music again and finds new options; your current picks are replaced.",
    icon: Volume2,
  },
  {
    name: "animate",
    label: "Animation",
    description: "Every part animated from its storyboard, playable here with its sound before anything is rendered.",
    willDo: "Writes the animation for every shot (Claude Opus), checks it with HyperFrames and fixes what fails. A few minutes per part, all parts at once.",
    redo: "Every part is animated again from its storyboard; with a note, each shot follows it.",
    icon: Film,
  },
];

const BY_NAME = Object.fromEntries(STEPS.map((s) => [s.name, s])) as Record<StepName, StepConfig>;

type Writer = StorySummary["writer"] | undefined;

/** Texts that change when the writers' room writes the story (one-part reels). */
const ROOM: Partial<Record<StepName, Partial<StepConfig>>> = {
  outline: {
    label: "Story",
    description: "Research, a winning reel to model on, and three takes; you pick one before the cast is made.",
    willDo: "Researches your topic on the web, picks the winning reel closest to your story, and writes three very different takes. You choose one, or edit it.",
    redo: "Three new takes replace these; with a note, the research stays and only the takes are rewritten.",
  },
  bible: { description: "The cast and places, made from the take you chose." },
  script: {
    description: "The words, written by one writer, judged like a viewer and next to the winning reel, then directed.",
    willDo:
      "Writes the words, writes alternatives for the key moments and keeps the best, has two viewers and an editor read it, rewrites from their notes (up to twice), keeps the best version and directs it. Takes a few minutes.",
    redo: "A note goes to the same writer with the words you saw; without one you get a fresh script.",
  },
  hooks: {
    description: "Pick which of the writer's five openings leads the reel.",
    willDo: "Nothing to write: the five openings come with the script.",
  },
};

export const stepConfig = (name: StepName, writer?: Writer): StepConfig =>
  writer === "room" && ROOM[name] ? { ...BY_NAME[name], ...ROOM[name] } : BY_NAME[name];

type StoryLike = Pick<Story, "steps" | "writer">;

/** The story's steps in its own order (the writers' room puts the story before the cast), with its texts. */
export const stepsFor = (story: StoryLike): StepConfig[] => story.steps.map((s) => stepConfig(s.name, story.writer));
const stepAt = (name: StepName, story: StoryLike, offset: number): StepConfig | null => {
  const steps = stepsFor(story);
  return steps[steps.findIndex((s) => s.name === name) + offset] ?? null;
};
export const previousStep = (name: StepName, story: StoryLike): StepConfig | null => stepAt(name, story, -1);
export const nextStep = (name: StepName, story: StoryLike): StepConfig | null => stepAt(name, story, 1);

/** A step that was skipped, or that this story does not use (the writers' room's judges replace the retention check). */
export const isSkipped = (note: string | null | undefined): boolean => note === "Skipped";
export const isNotUsed = (note: string | null | undefined): boolean => !!note?.startsWith("Not used");
export const isPassedOver = (note: string | null | undefined): boolean => isSkipped(note) || isNotUsed(note);

/** A step label inside a sentence: "Hooks and CTA" → "hooks and CTA" (lowercasing everything gave "cta"). */
export const inSentence = (label: string): string => label.charAt(0).toLowerCase() + label.slice(1);
export const isStepName = (x: unknown): x is StepName => typeof x === "string" && x in BY_NAME;

export interface StatusConfig {
  label: string;
  variant: "default" | "secondary" | "destructive" | "outline";
  className?: string;
  icon: LucideIcon; // running shows a Spinner instead
}

export const STATUSES: Record<StepStatus, StatusConfig> = {
  not_started: { label: "Not started", variant: "outline", className: "text-muted-foreground", icon: Circle },
  running: { label: "Running", variant: "secondary", icon: Circle },
  review: { label: "Waiting for you", variant: "default", icon: CircleDot },
  approved: { label: "Approved", variant: "secondary", icon: CircleCheck },
  failed: { label: "Failed", variant: "destructive", icon: CircleX },
  stale: { label: "Out of date", variant: "outline", className: "border-amber-500/60 text-amber-700 dark:text-amber-400", icon: History },
};

export const storyHref = (id: string, step?: StepName) =>
  `/stories/${encodeURIComponent(id)}${step ? `?step=${step}` : ""}`;
