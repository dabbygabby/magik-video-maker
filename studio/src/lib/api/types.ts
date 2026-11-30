// The API contract with the Python backend (reelgen/studio/schemas.py mirrors these shapes).
// Change both sides together.

export type LibraryKind = "cast" | "sets" | "props" | "looks" | "voices" | "sounds";

/** One reel (job) that used a library item. */
export interface Usage {
  job: string; // folder name under work/
  story: string; // story slug, e.g. "ramp" for ramp-p1 / ramp-design
  part: number | null; // 1, 2, 3 for series parts; null for design jobs and one-offs
  date: string; // YYYY-MM-DD of the job's last activity
  rendered: boolean; // out/<job>.mp4 exists
}

/** An image or file shown in an item's gallery. `src` is a URL path served by the backend (/files/...). */
export interface MediaRef {
  label: string;
  src: string;
}

/** A detail line, already formatted for display by the backend. */
export interface Fact {
  label: string;
  value: string;
}

export interface LibraryItem {
  kind: LibraryKind;
  id: string; // unique within its kind
  name: string;
  look: string | null; // look id for cast / sets / props / looks; null for voices and sounds
  summary: string; // one short line
  tags: string[];
  preview: string | null; // image URL path (SVG or PNG)
  audio: string | null; // audio URL path (voices, sounds)
  gallery: MediaRef[]; // more images: poses, views, set angles, sample frames
  palette: string[]; // hex colours
  facts: Fact[];
  origin: string; // the story it was first harvested from ("studio" for items made in the studio)
  used_in: Usage[]; // newest first
  uses: number; // used_in.length
  last_used: string | null; // YYYY-MM-DD
  source: "story" | "studio"; // harvested from a story, or made in the studio
  derived_from: string | null; // id of the item (same kind) this one was redrawn from
  retired: boolean; // hidden from lists unless asked for
  status: "draft" | "ready" | null; // looks made in the studio: a draft waits for approval; null for everything else
}

/** One reference screenshot for a new look (read in the browser, sent as base64). */
export interface LookImage {
  filename: string;
  content_base64: string; // PNG / JPEG / WebP, up to ~5 MB
}

/** POST /api/library/looks/{id}/refs → Task (trace_look). Adds 1-6 screenshots (a look holds at most 12) and traces again. */
export interface AddLookRefsRequest {
  images: LookImage[];
}

/** POST /api/library/looks → Task (make_look). Drafts the look, then draws its sample sheet. */
export interface NewLookRequest {
  name: string; // 2-40 chars
  description: string; // 10-3000 chars
  images: LookImage[]; // 0-6
  links?: string[]; // 0-3 Instagram reel or post URLs
}

/** GET /api/library/looks/{id}/source → what a look was learnt from (reel links, their frames, measured motion). */
export interface LookSourceLink {
  url: string;
  code: string;
  status: "pending" | "fetched" | "failed";
  error: string | null;
}
export interface LookSourceFrame {
  file: string;
  src: string; // image URL
  reel: string;
  t: number; // seconds into that reel
  picked: boolean;
}
export interface LookMotion {
  reels: number;
  seconds: number;
  cuts_per_10s: number;
  avg_shot_s: number;
  zooms_per_10s: number;
  pans_per_10s: number;
  camera_move_share: number;
  still_share: number;
}
/** What reels made in this look will use, already human-readable. */
export interface LookApplied {
  label: string;
  value: string;
}
export interface LookSource {
  links: LookSourceLink[];
  frames: LookSourceFrame[];
  motion: LookMotion | null;
  applied: LookApplied[];
  can_swap: boolean;
}
/** POST /api/library/looks/{id}/frames → Task (make_look with these frames). */
export interface SetLookFramesRequest {
  picked: string[]; // frame `file` values, 1-8
}

/** POST /api/library/looks/{id}/redo → Task (make_look with the note and the previous draft). */
export interface RedoLookRequest {
  note: string; // 3-1000 chars
}

export interface RecreationScore {
  layer: string; // framing | characters | shading | colour | light | backgrounds | titles
  score: number; // 0-10
  note: string;
}

export interface RecreationCheck {
  item: string; // sharp_corners | stiff | expression | invented | simplified | proportions | gaps
  ok: boolean;
  note: string;
}

/** One part of the picture refined in close-up (face, hands, title...). */
export interface RecreationRegion {
  id: string;
  what: string;
  reference: string; // close-up of the reference (PNG url)
  ours: string; // the same area of our drawing after this round (PNG url)
  before: number | null; // close-up score before this round's pass
  score: number | null; // close-up score after it (null when the check failed)
  checklist: RecreationCheck[];
  differences: string[];
}

/** One attempt at redrawing the picked reference screenshot as SVG. */
export interface RecreationRound {
  n: number; // 1-based
  kind: "whole" | "detail"; // whole: the picture laid out or re-laid; detail: parts refined in close-up
  regions: RecreationRegion[]; // detail rounds: the parts worked on
  checklist: RecreationCheck[]; // the critic's checklist over the whole picture
  diff: string | null; // where the two pictures differ most (heat map PNG url)
  render: string; // the recreation alone (PNG url)
  compare: string; // reference | recreation side by side (PNG url)
  svg: string; // the SVG's url
  overall: number | null; // the critic's 0-10; null when the critique failed
  verdict: string; // match | close | off
  scores: RecreationScore[];
  differences: string[]; // what is still off, most damaging first
  keep: string[];
  note: string | null; // the creator's note that asked for this round
  notes: string; // the illustrator's own remark
}

export interface LookLayer {
  name: string; // framing | characters | line | attitude | shading | colour | light | backgrounds | titles | motion
  findings: string[];
}

/** GET /api/library/looks/{id}/recreation: the look learned by recreating one reference screenshot. */
export interface LookRecreation {
  stage: "none" | "review" | "approved"; // none: not recreated yet (a look with no screenshots stays here)
  reference: string | null; // the picked screenshot cropped to its artwork
  why: string; // why this screenshot was picked
  summary: string; // what makes the look itself
  layers: LookLayer[];
  palette: string[];
  must_capture: string[];
  absent: string[]; // what this look does not have
  rounds: RecreationRound[]; // oldest first
  best_round: number | null; // highest overall so far
  approved_round: number | null;
}

/** POST /api/library/looks/{id}/recreate → Task (recreate_look). First run: analyse + up to 3 rounds; later: one more round. */
export interface RecreateLookRequest {
  note: string | null; // up to 1000 chars
}

/** POST /api/library/looks/{id}/recreation/approve → LookRecreation */
export interface ApproveRecreationRequest {
  round: number;
}

/** One reference screenshot of a look, before and after the phone app's interface was repainted. */
export interface TracedRef {
  n: number; // 1-based
  original: string;
  clean: string | null; // null until cleaned
  repainted: number; // share of the art that was repainted, 0-1
  textfree: string | null; // the picture with its lettering repainted away; null when it had none
  lettering: number; // share of the picture that was lettering, 0-1
}

export interface TracedPart {
  id: string;
  name: string;
  kind: string; // head, skin, hair, headwear, eyes, brows, nose, mouth, facial-hair, ears, glasses, neck, torso, arm, hand, ...
}

/** A block of lettering recorded as type: what it says and the font that sets it closest. */
export interface TracedType {
  text: string;
  font: string | null; // "Montserrat 500"
  match: "good" | "fair" | "poor" | null; // how close the font is to the lettering
  score: number | null; // ink overlap with the lettering, 0-1
  fill: string | null; // letter colour, #rrggbb
  outline: string | null; // outline colour, #rrggbb
}

/** One thing cut out of a reference (a character, a prop, a block of type, the background) and traced. */
export interface TracedSubject {
  id: string; // unique in the look, e.g. "r1-presenter"
  ref: number; // which screenshot it comes from
  name: string;
  kind: string; // character | prop | type | background
  crop: string; // the cleaned original, cut out
  tidy: string | null; // the traced, tidied drawing (PNG); null for type and background
  svg: string | null;
  compare: string | null; // crop | tidy side by side
  parts_sheet: string | null; // every part alone
  parts: TracedPart[];
  paths: number | null; // shapes in the tidy drawing
  diff: number | null; // mean pixel difference to the crop, 0-1 (lower is closer)
  error: string | null; // why this subject could not be traced
  before: string | null; // the trace before its hidden areas were filled (PNG); null if nothing was hidden
  hidden: number | null; // share that stood behind something else, 0-1
  hidden_line: string | null; // "28% was behind the balloon and the gas tank"
  flag: string | null; // why to pick another screenshot for this subject
  guessed: number | null; // shapes that continue under what was in front
  held_by: string | null; // id of the character holding this prop
  type: TracedType | null; // for a block of lettering
  clean?: string | null; // the character redrawn with clean shapes (PNG)
  clean_shapes?: number | null;
}

/** GET /api/library/looks/{id}/trace: the look learned by tracing its reference screenshots.
 *  POST /api/library/looks/{id}/trace → Task (trace_look). POST /api/library/looks/{id}/trace/approve → LookTrace. */
export interface LookTrace {
  stage: "none" | "review" | "approved";
  refs: TracedRef[];
  subjects: TracedSubject[];
  traced_at: string | null;
  cast?: boolean; // stories in this look build their characters from these drawings
  can_cast?: boolean;
  cast_note?: string | null; // why it cannot, when it cannot
  cast_faces?: string[]; // characters whose faces new characters are built on
}

/** POST /api/library/looks/{id}/trace/cast → LookTrace (4xx with a detail when it cannot be switched on). */
export interface CastSwitchRequest {
  enabled: boolean;
}

/** Fields a person can change on any item (stored in user.json; survives re-harvests). */
export interface ItemPatch {
  name?: string;
  summary?: string;
  tags?: string[];
  retired?: boolean;
}

export type TaskStatus = "queued" | "running" | "done" | "failed";

/** A long-running job (drawing a character takes 1-3 minutes), run by a worker process. */
export interface Task {
  id: string;
  action:
    | "draw_character"
    | "redraw_character"
    | "make_look"
    | "recreate_look"
    | "trace_look"
    | "story_bible"
    | "story_outline"
    | "story_script"
    | "story_hooks"
    | "story_polish"
    | "story_cast"
    | "story_kit"
    | "story_voices"
    | "story_sound"
    | "story_retention"
    | "story_storyboard"
    | "story_animate"
    | "design_voice"
    | "story_variant"
    | "story_render"
    | "character_test"
    | "story_make"
    | "story_cast_early"
    | "story_prepare"
    | "wave_drive"
    | "wave_new"
    | "wave_make"
    | "story_readback"
    | "scoreboard_template"
  label: string; // e.g. "Drawing Riya"
  status: TaskStatus;
  step: string; // what it is doing now, e.g. "Writing the character sheet", "Drawing", "Checking the drawing"
  created_at: string; // ISO timestamp
  finished_at: string | null;
  error: string | null;
  // the new library item, or the story whose step finished
  result:
    | { kind: LibraryKind; id: string }
    | { kind: "story"; id: string; step: StepName }
    | { kind: "make"; id: string; status: "done" | "failed" | "stopped"; failed: string[] }
    | null;
}

export type MakeNodeStatus = "waiting" | "running" | "done" | "kept" | "failed" | "blocked" | "missing" | "stopped";

export interface MakeRequest {
  from_scratch?: boolean;
  until?: string | null;
  only?: string[] | null;
}

export interface MakeRunNode {
  name: string;
  label: string;
  step: string | null;
  waits: string[];
  status: MakeNodeStatus;
  critical: boolean;
  calls: { n?: number; failed?: number; seconds?: number; queue_s?: number; to_request_s?: number } | null;
  started_at: string | null;
  ended_at: string | null;
  t0: number | null; // seconds from the run's start
  t1: number | null;
  seconds: number | null;
  attempts: number;
  progress: string | null;
  reason: string | null; // why it was kept, or why it is blocked
  error: string | null;
  warnings: string[];
}

export interface MakeRun {
  story: string;
  task_id: string | null;
  status: "running" | "done" | "failed" | "stopped";
  started_at: string | null; // local time, no zone
  finished_at: string | null;
  seconds: number | null;
  error: string | null;
  failed: string[];
  chain: string[]; // the pieces that set the total time
  warnings: string[];
  nodes: MakeRunNode[];
  // a quick story (starts from a ready world): "prep" while this is its preparation (started when the script is
  // approved), "make" once "Make it" runs; `queued` a "Make it" waiting for the preparation; `prep` the preparation
  // a make run started from (its pieces, shown before the run's own)
  kind: "make" | "prep";
  quick: boolean;
  queued: MakeRunQueued | null;
  prep: MakeRunPrep | null;
}

export interface MakeRunQueued {
  task_id: string | null;
  queued_at: string | null; // local time, no zone
}

export interface MakeRunPrep {
  status: "running" | "done" | "failed" | "stopped";
  started_at: string | null;
  finished_at: string | null;
  seconds: number | null;
  error: string | null;
  nodes: MakeRunNode[];
}

export interface DrawCharacterRequest {
  name: string;
  look: string; // look id
  brief: string; // who they are, age, appearance, clothes: free text
}

export interface RedrawCharacterRequest {
  note: string; // what to change, e.g. "make him older, grey beard"
  look: string; // the same look, or another look to make a sibling in that look
}

export interface AddVoiceRequest {
  voice_id: string; // ElevenLabs voice ID
  text?: string; // sample line; the backend has a Hinglish default
}

export interface VoiceSampleRequest {
  text: string;
}

export interface FreesoundHit {
  id: number;
  name: string;
  username: string;
  license: string; // short label, e.g. "CC0", "CC BY 4.0"
  duration: number; // seconds
  preview: string; // Freesound's HQ MP3 preview URL (plays straight from freesound.org)
  tags: string[];
  in_library: boolean;
}

export interface FreesoundSearch {
  count: number;
  results: FreesoundHit[];
}

export interface AddSoundRequest {
  freesound_id: number;
  query?: string; // the search that found it (saved as a tag)
  role?: string; // e.g. "sfx", "ambience", "turn_hit"
}

export interface KindSummary {
  kind: LibraryKind;
  label: string;
  count: number;
}

export interface LookRef {
  id: string;
  name: string;
  status?: "draft" | "ready" | null; // a studio look's review state; null for a built-in look
}

export interface LibrarySummary {
  kinds: KindSummary[]; // always all six kinds, in sidebar order
  looks: LookRef[];
  harvested_at: string | null; // ISO timestamp of the last harvest
}

// ---------------------------------------------------------------------------- stories (slice 3)

/** The steps of a story, in order. Each waits for the creator's approval before the next can run. */
export type StepName =
  | "source"
  | "bible"
  | "outline"
  | "script"
  | "hooks"
  | "retention"
  | "cast"
  | "kit"
  | "storyboard"
  | "voices"
  | "sound"
  | "animate";
export type StepStatus = "not_started" | "running" | "review" | "approved" | "failed" | "stale";

export interface StepState {
  name: StepName;
  label: string; // "Source", "Story bible", "Script", "Hooks and CTA", "Polish", "Cast drawings", "Sets and props", "Retention check", "Voices", "Sound", "Storyboard", "Animation"
  status: StepStatus; // review = done and waiting for you; stale = an earlier step changed since it ran
  task_id: string | null; // the running or last task
  error: string | null;
  note: string | null; // the note the last run followed
  updated_at: string | null; // ISO timestamp
  approved_at: string | null;
}

export interface StorySource {
  kind: "transcript" | "brief";
  transcript: string | null; // repo-relative path of the transcript file (for a brief: the generated source.json)
  brief: string | null; // the pasted brief
  excerpt: string; // first ~1200 characters of the source text
  words: number;
}

export type StoryLanguage = "hinglish" | "english" | "hindi";

export type Goal = "story" | "educate" | "sell";
export type Pace = "fast" | "measured";
export interface AskChoice {
  kind: "send" | "keyword";
  at: "middle" | "end";
  offer?: string | null; // a channel offer id (keyword asks)
  keyword?: string; // stored asks only
  gives?: string; // stored asks only
}
export type Asks = AskChoice[] | "writer"; // "writer" = the writer's rules or the copied template decide
export interface Offer {
  id: string;
  keyword: string;
  gives: string;
}
export interface GoalDefaults {
  asks: Asks;
  pace: Pace;
}

export type StoryMechanic = "none" | "spot_it" | "pov_choice" | "comments_decide" | "guess";

export interface StorySummary {
  goal?: Goal; // what the reel is for
  asks?: Asks; // what it asks the viewer to do
  pace?: Pace | null; // the story's own pace choice (null = the goal's default)
  pace_now?: Pace; // the pace it plans with
  mechanic?: StoryMechanic; // a story mechanic ("none" for older stories)
  writer: "room" | "classic"; // one-part stories are written by the writers' room
  telling: string; // the creator's own telling of the story (may be empty)
  cast_from: string | null; // the story whose cast and sets (with their drawings) this story started from, or null
  quick: boolean; // starts from a ready world: prepared when the script is approved, so "Make it" takes about a minute
  prep_status: "queued" | "running" | "done" | "failed" | "skipped" | null; // that preparation; null before it starts
  id: string; // also the work/ folder name; the bible lives in work/<id>-design/
  title: string;
  look: string;
  parts: number;
  language: StoryLanguage; // captions and voice language; script line fields keep their names
  length_s: number | null; // the creator's own length in seconds, or null = Claude decides
  length_chosen: number | null; // the length the script writer chose (seconds); null before the script
  format: string; // list, story, explainer, ...
  production: string; // animation, talking_head, ...
  origin: "studio" | "terminal"; // made here, or found in work/ from the command line
  channel: string | null; // the channel (id) the story belongs to
  genre: string | null;
  current: StepName; // the first step that isn't approved
  current_status: StepStatus;
  updated_at: string;
  steps: StepState[]; // always every step, in order
}

export interface Story extends StorySummary {
  source: StorySource;
}

export interface CreateStoryRequest {
  title: string; // may be empty: the story bible names it
  look: string;
  parts: 1 | 3;
  language?: StoryLanguage; // default hinglish
  length_s?: number | null; // omit or null = Claude decides
  format?: string; // default story
  production?: string; // default animation
  telling?: string; // one-part stories: how the creator would tell it
  channel?: string | null; // the channel this story belongs to
  mechanic?: StoryMechanic; // default none
  goal?: Goal | null; // null or omitted = the channel's default
  asks?: AskChoice[] | "writer" | null;
  pace?: Pace | null;
  from_templates?: boolean; // one-part room stories: write on a winning reel's skeleton (default true when the channel has templates)
  template?: string | null; // force this template; null = Claude picks 3
  cast_from?: string | null; // start from this story's cast and sets (same look; its cast must be drawn); omit = a new cast
  source: { kind: "transcript"; transcript: string } | { kind: "brief"; brief: string };
}

export interface SetReelRequest {
  goal?: Goal | null;
  asks?: AskChoice[] | "writer" | null;
  pace?: Pace | "default" | null; // "default" clears the story's own pace
}

export interface SetKindRequest {
  format: string;
  production: string;
}

export type StorySourceRequest = CreateStoryRequest["source"];

export interface SetLengthRequest {
  length_s: number | null; // null = back to Claude decides
}

export interface SuggestKindResponse {
  format: string;
  length_s: number; // 30, 45, 60 or 90; only a hint, never fills the length field
  why: string;
}

export interface SetLanguageRequest {
  language: StoryLanguage;
}

/** A transcript file in input/. */
export interface SourceFile {
  path: string; // repo-relative, e.g. "input/Ramps-Bet-on-AI.srt"
  name: string;
  size: number;
  modified: string;
  video: string | null; // a video with the same name, when there is one
}

export interface UploadTranscriptRequest {
  filename: string; // .srt, .vtt or .json
  content: string; // the file's text, at most 2 MB
}

/** One picture of a story's design kit that can be redrawn on its own. */
export interface DrawingRef {
  kind: "character" | "view" | "pose" | "prop" | "angle" | "drag" | "height";
  id: string; // character id ("all" for kind drag), prop id or angle name
  setting?: string | null; // angle: the setting it belongs to
  pose?: string | null; // pose: sitting | kneeling | lying
  pick?: string | null; // character: switch to this candidate version instead of redrawing
  view?: string; // view: three_quarter | side | back ("all" when asking for every missing angle)
  height?: string | null; // low | high: a character's drawing from below/above (kind height) or a set angle's (kind angle; decision 0041)
}

/** Voices step: voice one scene again (with the note as a delivery direction). */
export interface SceneRef {
  kind: "scene";
  part: number;
  id: string; // scene id
}

/** Sound step: mix every part again with the current sound picks. */
export interface MixRef {
  kind: "mix";
}

/** Retention check: apply these suggested rewrites to the script and check again (before any voice is made). */
export interface FixesRef {
  kind: "fixes";
  ids: string[]; // RetentionFix ids
}

/** Storyboard: plan one shot again with a note (the rest of its part stays as it is).
 *  Animation: rewrite that shot's animation from a note (the plan stays as it is). */
export interface ShotRef {
  kind: "shot";
  part: number;
  id: string; // shot id, e.g. "p1s2_a"
}

/** Storyboard: plan one part again (with the note, if any). Animation: animate one part again. */
export interface PartRef {
  kind: "part";
  part: number;
}

export type StepItem = DrawingRef | SceneRef | MixRef | FixesRef | ShotRef | PartRef;

export interface RunStepRequest {
  note?: string; // what to change compared with the last version
  item?: StepItem; // redo only this piece; the step must have run before
}

export interface BibleCharacter {
  id: string;
  name: string;
  role: string;
  age: string;
  look: string;
  outfit: string;
  palette: string[];
  personality: string;
  library_id: string | null; // set when the creator swapped in a library character
  preview: string | null; // that library character's drawing
}

export interface BibleSetting {
  id: string;
  name: string;
  description: string;
}

export interface StoryBible {
  title: string;
  logline: string;
  genre: string;
  mood: string;
  characters: BibleCharacter[];
  settings: BibleSetting[];
}

export interface SwapCharacterRequest {
  library_id: string; // a cast item in the story's look
}

export interface ScriptLine {
  index: number; // position in its scene
  beat: string; // hook | proof | turn | rehook | item | reveal | cta | ""
  speaker: string; // "narrator" or a character id
  hinglish: string;
  devanagari: string; // what the voice reads
  delivery: string;
  picture: string; // what the viewer sees
  before: string | null; // the wording before polish changed it (stories polished before Polish left the flow)
}

export interface ScriptScene {
  id: string;
  place: string;
  characters: string[];
  lines: ScriptLine[];
}

/** What keeps a viewer watching, planned before the lines. */
export interface ScriptPlan {
  promise: string;
  value: string;
  pull: string;
  rehooks: string[];
}

export interface ScriptPart {
  part: number;
  title: string;
  hook_text: string | null; // the on-screen hook card (after the hooks step)
  cta_text: string | null; // the closing card
  cta_kind: string | null;
  send_to: string;
  send_reason: string;
  takeaway: string;
  hud: { label: string; total: number } | null;
  cliffhanger: string;
  words: number;
  seconds: number; // estimated voice length
  target_seconds?: number | null; // the length this part was written for
  seconds_why?: string; // why Claude chose it
  plan?: ScriptPlan | null;
  checks: string[]; // rule problems; empty means every check passes
  scenes: ScriptScene[];
}

export const EDITOR_SCORES = [
  "makes_sense",
  "no_contradictions",
  "one_arc",
  "cause_and_effect",
  "every_line_earns",
  "ending_pays_off_hook",
  "would_post",
] as const;

export interface EditorProblem {
  part: number;
  scene: string; // "" when about the whole part
  line: number; // -1 when about the scene or part
  what: string;
  fix: string;
}

export interface EditorVerdict {
  scores: Record<string, number>; // 1-5
  problems: EditorProblem[];
  summary: string;
}

/** The story editor's read of the script, before the creator saw it. */
export interface ScriptEditor {
  passed: boolean;
  rounds: number; // how many versions were written
  verdict: EditorVerdict;
  history: { round: number; scores: Record<string, number>; passed: boolean }[];
}

/** A "should" rule the script doesn't meet (advice, not a blocker). */
export interface ScriptAdvice {
  title?: string;
  rule?: string;
  problem?: string;
}

export interface OutlineAngle {
  title: string;
  logline: string;
  who: string;
  want: string;
  what_goes_wrong: string;
  turns: string[];
  payoff: string;
  ending: string;
}

export interface StoryOutline {
  angles: OutlineAngle[];
  chosen: number;
  edited: string | null; // the creator's own wording of the chosen angle
  recommended: number;
  why: string;
}

export interface RoomFact {
  fact: string;
  source: string;
  use: string;
}

export interface RoomModel {
  mode?: "template"; // absent = a reel-study reel
  reel: string;
  why: string;
  format: string;
  language: string;
  views: number;
  duration: number;
  structure: string;
  templates?: string[]; // mode "template": the 3 template ids
  fit?: { id: string; why: string }[];
}

export interface RoomTake {
  title: string;
  angle: string;
  tone: string;
  story: string;
  point: string;
  value: string;
  send_to: string;
  uses: string[];
  shape: string;
  template?: string; // the template this take is written on
  template_name?: string;
  map?: string; // how the story fills the skeleton
  pull?: { level: "everyone" | "most" | "niche"; why: string } | null; // who in the audience wants it
}

export interface RoomRound {
  round: number;
  mean: number;
  swiped: boolean;
  passed: boolean;
  hold_up: string;
}

export interface RoomViewer {
  score: number;
  swiped_at: number | null;
  remember: string;
  send_to: string;
  biggest_fix: string;
  confusing: string[];
}

export type ScriptRating = "keep" | "meh" | "bad";

export interface RoomRatingEntry {
  at: string;
  rating: ScriptRating;
  why: string;
  round: number | null;
  title: string;
}

/** What the writers' room found, wrote and how its judges scored it. */
export interface StoryRoom {
  facts: RoomFact[];
  situations: string[];
  terms: string[];
  risks: string[];
  model: RoomModel | null;
  takes: RoomTake[];
  recommended: number;
  why: string;
  chosen: number | null;
  edited: string | null;
  rounds: RoomRound[];
  best: number | null;
  viewers: RoomViewer[];
  vs_winner: string;
  hold_up: string;
  fixes: string[];
  ratings: RoomRatingEntry[];
}

export interface TakeChoice {
  chosen: number;
  edited?: string | null;
}

export interface RatingRequest {
  rating: ScriptRating;
  why?: string;
}

export interface OutlineChoice {
  chosen: number;
  edited?: string | null;
}

export interface StoryScript {
  title: string;
  logline: string;
  parts: ScriptPart[];
  editor?: ScriptEditor | null;
  advice?: ScriptAdvice[] | null;
  rulebook_version?: number | null; // the published rulebook the script was written with
  hooks_rulebook_version?: number | null; // and the one the hooks and CTA were rewritten with
}

/** One of the five hooks of a part (angles: HookAngle). */
export interface HookVariant {
  index: number;
  angle: HookAngle | ""; // "" for hooks written before variants
  opening: { speaker: string; hinglish: string }[];
  hook_text: string;
  why: string;
  advice: string[]; // "should" rules this hook doesn't meet
}

export interface HookPart {
  part: number;
  main: number; // the hook the story is built on
  claude_main: number; // the hook Claude would post first
  variants: HookVariant[];
}

export interface StoryHooks {
  parts: HookPart[];
}

/** Edit one hook: new opening lines (an empty devanagari keeps the old one) and/or card text. */
export interface HookVariantEdit {
  opening?: { hinglish: string; devanagari?: string }[];
  hook_text?: string;
}

export interface LineEdit {
  part: number;
  scene: string;
  line: number;
  hinglish: string;
  devanagari: string;
  delivery?: string;
  beat?: string;
}

// ---------------------------------------------------------------------------- design (slice 4)

/** A picture in the story's design kit: drawn (src) or only planned / failed (src null). */
export interface Drawing {
  ref: DrawingRef;
  label: string; // "Front", "Three-quarter", "Sitting", "Wide", or the prop's name
  src: string | null; // /files/work/...?v=<mtime>; changes after every redraw
  brief: string | null; // what was asked for (kit pictures); null for the cast's front drawings
  from_library: boolean; // copied from a library item rather than drawn for this story
  joints?: string | null; // a side view: "Walks with joints", or why it walks as a drawing (decision 0033)
}

/** One candidate version of a character built from the look's traced drawings. */
export interface CastCandidate {
  id: string;
  src: string | null;
  built_from: string;
  fit: boolean;
  note: string | null;
  score: number | null;
}

export interface CastLineup {
  picture: string | null; // all versions gesturing, one sheet
  picked: string | null; // id of the candidate in use
  candidates: CastCandidate[];
}

export interface DesignCharacter {
  id: string;
  name: string;
  role: string;
  library_id: string | null;
  palette: string[];
  front: Drawing;
  extras: Drawing[]; // three-quarter view, then poses
  lineup?: CastLineup | null; // set when built from the look's traced drawings
  test_video?: string | null; // the character's animation test (MP4 URL), null until made
  drag_parts?: string[]; // floppy parts its drawings have (hair, dupatta...), front first
  drag_checked?: boolean; // "Mark floppy parts" has run for it
  drag_note?: string | null; // why a drawing could not take its floppy parts
}

export interface DesignSet {
  id: string;
  name: string;
  description: string;
  angles: Drawing[]; // drawn or planned camera angles of this place (1296x2304 SVGs; the frame is the centre 1080x1920)
}

/** GET /api/stories/{id}/design: the cast drawings (cast step) and the sets, props, poses and views (kit step). */
export interface StoryDesign {
  characters: DesignCharacter[];
  sets: DesignSet[]; // every place in the bible
  props: Drawing[];
  planned: boolean; // the kit step has made its plan
  alike?: string[]; // characters whose silhouettes look alike (appeal check)
}

// ---------------------------------------------------------------- voices and sound (slice 5)

/** A voice that can read lines: a library voice item (its ElevenLabs voice ID or chatterbox:<name>, and a sample to play). */
export interface VoiceRef {
  library_id: string;
  voice_id: string; // ElevenLabs voice ID, or chatterbox:<name> for a local voice
  name: string;
  sample: string | null; // audio URL
}

/** One Voice Design preview, waiting for the creator to keep it or not. */
export interface VoicePreview {
  generated_voice_id: string;
  audio: string; // URL of the preview mp3
}

export interface CharacterVoice {
  id: string; // character id (the script's speaker)
  name: string;
  role: string;
  lines: number; // lines this character speaks across all parts
  voice: VoiceRef | null; // null = the narrator reads their lines
  suggested_description: string; // a Voice Design description built from the story bible
  design: { description: string; previews: VoicePreview[] } | null; // the last Voice Design run
}

export interface VoicedLine {
  speaker: string;
  hinglish: string;
  start: number; // seconds in the part's voice track
  end: number;
}

export interface VoicedScene {
  id: string;
  place: string;
  start: number;
  end: number;
  note: string | null; // the delivery direction it was last voiced with
  takes: number; // how many times it has been redone
  lines: VoicedLine[];
}

export interface VoicedPart {
  part: number;
  title: string;
  audio: string | null; // the part's voice track (audio_voice.wav?v=<mtime>); null before it is voiced
  duration: number | null;
  scenes: VoicedScene[];
  checks: RetentionCheck[]; // the reel study's voice numbers (advice)
}

/** GET /api/stories/{id}/voices */
export interface StoryVoices {
  narrator: VoiceRef;
  characters: CharacterVoice[]; // characters who speak in the script (the narrator excluded)
  parts: VoicedPart[]; // every part; audio null until voiced
  library: VoiceRef[]; // voices to choose from
}

export interface SetVoiceRequest {
  library_id: string | null; // a library voice; null (characters only) = the narrator reads their lines
}

export interface DesignVoiceRequest {
  description: string; // what the voice sounds like; the backend adds the character's lines as the sample text
}

export interface KeepVoiceRequest {
  generated_voice_id: string; // one of the design's previews
  name?: string; // library name; defaults to "<character name> (<story title>)"
}

export interface SoundCandidate {
  freesound_id: number;
  name: string;
  username: string;
  license: string; // "CC0", "CC BY 4.0", ...
  duration: number; // seconds
  preview: string; // Freesound's HQ MP3 preview URL (plays straight from freesound.org)
}

export type SoundRole = "music" | "hit" | "ambience" | "sfx";

/** A place in the mix that takes one sound, with up to 3 candidates to choose from. */
export interface SoundSlot {
  id: string; // "music", "hit:whoosh", "p1:p1s1:amb", "p1:p1s1:fx1"
  role: SoundRole;
  label: string; // "Music bed", "Whoosh", "Ambience", "Phone ringtone vibrating"
  scene: string | null; // ambience and sfx: the scene
  line: number | null; // sfx: the line it plays on
  query: string; // what was searched for
  candidates: SoundCandidate[];
  chosen: number | null; // freesound id; null = no sound here
}

/** A turn or reveal line and the hit type it gets. */
export interface HitLine {
  scene: string | null;
  line: number | null;
  type: string; // whoosh | pop | riser | ding | glitch | impact
  text: string; // the line's Hinglish (may be empty for cut and end hits)
  at: "line" | "cut" | "end"; // cut hits land on a picture cut, the end hit is the sting at the end
  t: number | null; // time in seconds
}

/** A track a reference reel uses from Instagram's music library (we never put it in our file). */
export interface SoundTrack {
  title: string;
  artist: string | null;
  reel: string; // the reel's code or study id
  creator: string | null; // Instagram username, no @
  url: string | null; // the reel on Instagram (its audio name there opens "Use audio")
  views: number | null;
  start_ms: number | null; // where in the song the reel starts, when Instagram says
}

export interface SoundReferenceReel {
  id: string;
  creator: string | null;
  views: number | null;
  url: string | null;
  seconds: number | null;
}

/** Where the sound was learnt from and what it set (decision 0036). */
export interface SoundReference {
  source: "look" | "study";
  label: string;
  reels: SoundReferenceReel[];
  applied: LookApplied[];
  tracks: SoundTrack[]; // most viewed first; [] when the reels use their own audio
  notes: string[];
}

/** One measure of our mix next to the reference's. */
export interface SoundMatchRow {
  id: string;
  label: string;
  reference: string;
  ours: string;
  ok: boolean | null; // null = information only
}

export interface SoundPart {
  part: number;
  title: string;
  audio: string | null; // the part's final mix (audio.wav?v=<mtime>); null before it is mixed
  slots: SoundSlot[]; // ambience per scene, then the script's sound effects
  hits: HitLine[];
  checks: RetentionCheck[]; // the reel study's sound numbers (advice)
  match: SoundMatchRow[]; // our mix measured like the reference; [] before mixing or without one
}

/** GET /api/stories/{id}/sound */
export interface StorySound {
  planned: boolean; // the sound step has run its plan
  music: SoundSlot | null; // one music bed for every part (the series sounds like one series)
  hits: SoundSlot[]; // one slot per hit type in use: the story's hit palette
  parts: SoundPart[];
  mix_stale: boolean; // a pick changed since the parts were mixed
  reference: SoundReference | null; // null: no reference reels
}

export interface ChooseSoundRequest {
  freesound_id: number | null; // one of the slot's candidates; null = no sound
}

// ---------------------------------------------------------------- retention check (optional, after Voices)

export type CheckStatus = "pass" | "warn" | "fail";

/** One retention rule tested on a voiced part (rules from the 20 Nov Instagram retention curves). */
export interface RetentionCheck {
  id: string; // "R1", "R2", ...
  title: string; // "The proof comes right after the hook"
  status: CheckStatus; // warn = a low-confidence rule, or close to the limit
  detail: string; // what was measured: "The proof starts at 3.6 s (rule: by 4.5 s)"
  why: string; // the evidence behind the rule, one sentence
  line: { scene: string; line: number } | null; // the line it points at, when there is one
}

/** A suggested rewrite of one line that fixes a failing check. */
export interface RetentionFix {
  id: string;
  check: string; // the check it fixes ("R1")
  part: number;
  scene: string;
  line: number;
  before: string; // the line's Hinglish now
  hinglish: string; // the suggested wording
  devanagari: string;
  why: string;
}

export interface RetentionPart {
  part: number;
  title: string;
  duration: number | null; // seconds (estimated from the script before the voice exists)
  checks: RetentionCheck[];
  fixes: RetentionFix[];
}

/** GET /api/stories/{id}/retention */
export interface StoryRetention {
  checked: boolean; // the step has run
  checked_at: string | null; // ISO timestamp
  estimated: boolean; // line times are estimated from the script (the check runs before the voice exists)
  rules_version: number; // rules/retention.json version the check used (the current version before the first run)
  rules_updated: string; // when those rules were last updated (YYYY-MM-DD)
  rules_source: string; // the data they were learned from
  parts: RetentionPart[];
}

// ---------------------------------------------------------------- storyboard (slice 6)

/** A box in the 1080x1920 frame, in frame pixels (before the camera's zoom). */
export interface FrameBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface StoryboardActor extends FrameBox {
  id: string;
  name: string;
  src: string; // the drawing for this pose and view (SVG URL)
  flip: boolean; // facing left: mirror it around its ground point (the box's own coordinates already account for it)
  pose: string; // standing | sitting | kneeling | lying
  view: string; // front | three_quarter
  speaking: boolean; // speaks during the shot
  subject: boolean; // the shot's main subject (decision 0039)
  tilt?: string | null; // CSS transform of the camera-height tilt; null at eye level or for a drawing from that height (decision 0041)
  tilt_origin?: string | null; // "Xpx Ypx" inside the box
}

export interface StoryboardProp extends FrameBox {
  id: string;
  src: string; // SVG URL
  flip?: boolean; // mirrored: the side the camera sees faces the other way than drawn (decision 0034)
  tilt?: string | null; // as StoryboardActor.tilt (decision 0041)
  tilt_origin?: string | null;
}

export interface ShotCamera {
  type: string; // static | push_in | pull_out | pan_left ... | crash_zoom | whip_pan | orbit_left | orbit_right
  from: number; // zoom at the start of the shot (1 = the whole frame)
  to: number; // zoom at the end
  focus_x: number; // zoom centre, 0-1 of the frame width
  focus_y: number; // 0-1 of the frame height
  shake: number; // handheld jitter layered on the move, 0-1 (decision 0035)
  orbit_to: string | null; // the other drawing of the place an orbit ends on
}

export interface LineCheck {
  verdict: "yes" | "partly" | "no"; // does the picture show what the line says
  shows: string;
  missing: string;
  fix: string; // none | plan | drawing
}

export interface LineCheckSummary {
  made_at: string;
  yes: number;
  partly: number;
  no: number;
  key_no: number;
}

export interface StoryboardShot {
  id: string;
  start: number; // seconds in the part
  end: number;
  scene: string;
  setting: string;
  setting_name: string;
  angle: string;
  framing: string; // close_up | medium | wide | ...
  camera_height?: string; // eye | low | high (decision 0041)
  transition_in: string; // cut | continuous | dip_to_black | ...
  camera: ShotCamera;
  set: string | null; // the set angle's SVG URL: 1296x2304, the frame is its centre 1080x1920 (offset 108, 192)
  actors: StoryboardActor[]; // back to front
  props: StoryboardProp[]; // props standing in the set (held ones are listed in `held`)
  held: string[]; // e.g. "Rakesh Verma holds phone"
  beat: string; // what happens in the shot, in the planner's words
  lines: { speaker: string; hinglish: string; check?: LineCheck | null }[]; // spoken during the shot
  subject: string | null; // the main subject's id: the quoted speaker, else the line's subject, else the shot's actor (decision 0039)
}

export interface StoryboardPart {
  part: number;
  title: string;
  duration: number | null;
  audio: string | null; // the part's mix (or its voice track before the mix), to play along; null while estimated
  estimated: boolean; // planned on line times estimated from the script; Voices re-times it to the real voice
  shots: StoryboardShot[]; // empty until the part is planned
  rulebook_version: number | null; // the published rulebook it was planned with; null when planned without one
  checks: RetentionCheck[]; // the reel study's face checks, from the plan (advice)
  line_check?: LineCheckSummary | null; // the per-line picture check of the made reel
}

/** GET /api/stories/{id}/storyboard */
export interface StoryStoryboard {
  parts: StoryboardPart[];
}

// ---------------------------------------------------------------- animation (slice 7)

export interface AnimationShot {
  id: string;
  start: number;
  end: number;
  framing: string;
  beat: string; // what happens in the shot (from the plan)
}

export interface AnimationPart {
  part: number;
  title: string;
  duration: number | null;
  /** The HyperFrames composition (composition/index.html?v=<mtime>), null until the part is animated. It holds one
   *  paused GSAP timeline at window.__timelines.main; clips (class "clip", data-start, data-duration) show over
   *  [start, start + duration). The player seeks the timeline to the audio's time on every frame. */
  src: string | null;
  audio: string | null; // the part's mix (or voice track) to play along
  shots: AnimationShot[];
  rounds: number; // fix rounds the compose stage needed
  errors: number; // HyperFrames check errors left (0 when it passed)
  warnings: number;
  checks: RetentionCheck[]; // the reel study's picture checks: changes measured on the animation, faces from the plan
}

/** GET /api/stories/{id}/animation */
export interface StoryAnimation {
  parts: AnimationPart[];
}

export type HookAngle = "pain" | "number" | "question" | "surprise" | "claim";

export interface Render {
  status: "rendering" | "done" | "failed";
  url: string | null;
  made_at: string | null;
  cuts?: Partial<Record<"instagram" | "youtube", string>>; // the per-platform cuts (channel stories), as download urls
  cut_errors?: Record<string, string>;
}

export type VariantStatus = "not_made" | "making" | "made" | "failed" | "stale";

export interface VariantHook {
  index: number;
  angle: string;
  hook_text: string;
}

export interface HookVariant extends VariantHook {
  opening_text: string;
  status: VariantStatus;
  error: string | null;
  src: string | null;
  audio: string | null;
  render: Render | null;
}

export interface PartVariants {
  part: number;
  main: VariantHook & { render: Render | null };
  variants: HookVariant[];
  caption?: string; // copy-ready Instagram caption
  pinned_comment?: string; // copy-ready pinned comment
}

/** GET /api/stories/{id}/variants */
export interface VariantsView {
  parts: PartVariants[];
}

/** POST /api/stories/{id}/render (variant null = the main video) */
export interface RenderVideoRequest {
  part: number;
  variant: number | null;
}

// ---- Reel study (examples/reel-study/game/web/api.md) ----

export type StudyJobStatus = "queued" | "ready" | "waiting" | "running" | "done" | "failed" | "cancelled";
export type StudyJobAction = "start" | "cancel" | "discard" | "refresh";
export type StudyTaskKind = "research" | "anatomy" | "advice";
export type StudyMetric = "share_rate" | "views_per_day" | "views_per_follower";
export type StudyEntryRank = "core_rule" | "rule" | "hypothesis" | "bench" | "common_sense" | "retired" | (string & {});
export type StudyEntryStatus = "active" | "bench" | "common_sense" | "technique" | "retired" | (string & {});
export type StudyClaimResult = "win" | "obvious" | "loss" | "shared_miss" | "cannot_tell" | "not_counted";
export type StudyRoundJob =
  | "hook" | "promise" | "proof" | "list_item" | "turn" | "explain" | "story" | "payoff" | "ask" | "other";
export type StudyFormat = "list" | "story" | "explainer" | "demo" | "skit" | "opinion" | "news";

export interface StudyMeta {
  built_at: string;
  rulebook_version: number;
  rulebook_updated: string;
}

export interface StudyCounts {
  active: number;
  core_rule: number;
  rule: number;
  hypothesis: number;
  bench: number;
  common_sense: number;
  retired: number;
  reels_scored: number;
  reels_in_play: number;
  [key: string]: number;
}

export interface StudyReel {
  id: string;
  source: string | null;
  creator: string | null;
  views: number | null;
  url: string | null;
  format: string | null;
  duration: number | null;
  played: string | null;
  rulebook_version: number | null;
  status: "scored" | "dealt" | "in_play" | (string & {});
  rounds: number | null;
  scored_rounds: number[] | null;
  book_total: number | null;
  twin_total: number | null;
  lead: number | null;
  book_ends: number | null;
  twin_ends: number | null;
  hook_book: number | null;
  hook_twin: number | null;
  hook_lead: number | null;
  // from the reel's job (latest snapshot); null when unknown
  likes?: number | null;
  comments?: number | null;
  shares?: number | null;
  share_rate?: number | null;
  views_per_day?: number | null;
  followers?: number | null;
  views_per_follower?: number | null;
  posted?: string | null;
  language?: string | null;
  verified?: boolean | null;
  job_id: string | null;
}

export interface StudyMovement {
  date: string;
  reel: string | null;
  entry_id: string;
  statement: string;
  from_state: string | null;
  to_state: string | null;
  why: string | null;
}

export interface StudyOverview {
  meta: StudyMeta;
  counts: StudyCounts;
  reels: StudyReel[];
  movements: StudyMovement[];
}

export interface StudyEntry {
  id: string;
  statement: string;
  applies_to: string;
  rank: StudyEntryRank;
  status: StudyEntryStatus;
  source: string | null;
  born_from: string | null;
  added: string | null;
  note: string | null;
  wins: number;
  obvious: number;
  losses: number;
  shared_misses: number;
  cannot_tell: number;
  net: number;
  reels_count: number;
  win_creators: string[];
  waiting?: boolean;
  technique?: string | null;
  merged_into?: string | null;
  family_of?: string[] | null;
  from_advice?: string | null;
}

export interface StudyEntryLog {
  reel: string;
  round: number;
  t: number | string | null;
  claim: string;
  result: StudyClaimResult;
  why: string | null;
}

export interface StudyEntryHistory {
  date: string;
  reel: string | null;
  from_state: string | null;
  to_state: string | null;
  why: string | null;
}

export interface StudyEntryDetail {
  entry: StudyEntry;
  log: StudyEntryLog[];
  history: StudyEntryHistory[];
}

export interface StudyCandidate {
  idx: number;
  confidence: number;
  said: string | null;
  job: string | null;
  job_note: string | null;
  shown: string | null;
  on_screen_text: string | null;
  change: string | null;
  ends: boolean | null;
  s_job: number | null;
  s_shape: number | null;
  s_picture: number | null;
  s_topic: number | null;
  total: number | null;
  ends_right: boolean | null;
  note: string | null;
}

export interface StudyClaim {
  entry_id: string;
  claim: string;
  follows: boolean | null;
  inverted: boolean | null;
  came_true: string | null;
  twin_had_it: boolean | null;
  result: StudyClaimResult | null;
  why: string | null;
}

export interface StudyRound {
  round: number;
  is_hook: boolean;
  scored: boolean;
  t0: number;
  t1: number;
  actual_said: string | null;
  actual_job: string | null;
  actual_summary: string | null;
  notes: string | null;
  book_expected: number | null;
  twin_expected: number | null;
  lead: number | null;
  locked_at: string | null;
  sealed_when_locked: boolean | null;
  book_sha: string | null;
  twin_sha: string | null;
  book_reasoning: string | null;
  twin_reasoning: string | null;
  candidates: { book: StudyCandidate[]; twin: StudyCandidate[] };
  claims: StudyClaim[];
  surprises: { both_missed: string[]; only_book: string[]; only_twin: string[] };
  shots: { t: number; url: string }[];
  audits: { role: "book" | "twin" | "judge" | "briefer" | (string & {}); files_read: number; outside: string[] }[];
}

export type StudyLayerScores = { job: number; shape: number; picture: number; topic: number };

export interface StudyLayers {
  book: StudyLayerScores;
  twin: StudyLayerScores;
}

export interface StudyReelDetail {
  reel: StudyReel;
  layers: StudyLayers | null;
  rounds: StudyRound[];
}

export interface StudyAnatomyBeat {
  t0: number;
  t1: number;
  role: StudyRoundJob | (string & {});
  what: string | null;
  picture: string | null;
}

export interface StudyAnatomy {
  reel: string;
  version: number;
  made: string;
  model: string | null;
  seconds: number | null;
  cost_usd: number | null;
  screenshots_sent: number | null;
  format: string | null;
  production: string | null;
  measured: {
    duration_s?: number | null;
    words?: number | null;
    words_per_second?: number | null;
    words_per_second_by_third?: number[] | null;
    first_word_s?: number | null;
    hook_words?: string | null;
    words_in_first_3s?: number | null;
    silences?: number | null;
    longest_silence_s?: number | null;
    silent_share?: number | null;
    silent_tail_s?: number | null;
    speakers?: number | null;
    speaker_switches?: number | null;
    sound_tags?: { t: number; tag: string }[] | null;
    language?: string | null;
    picture?: {
      seconds?: number | null;
      big_changes?: number | null;
      change_seconds?: number[] | null;
      changes_per_10s?: number | null;
      longest_still_s?: number | null;
      mean_difference?: number | null;
    } | null;
    [key: string]: unknown;
  };
  read: {
    format?: string | null;
    format_detail?: string | null;
    production?: string | null;
    topic?: string | null;
    audience?: string | null;
    hook?: {
      said?: string | null;
      on_screen?: string | null;
      picture?: string | null;
      type?: string | null;
      promise?: string | null;
      promise_clear_at?: number | null;
    } | null;
    first_proof?: { t?: number | null; what?: string | null } | null;
    beats?: StudyAnatomyBeat[] | null;
    turns?: { t: number; kind: string | null; what: string | null }[] | null;
    payoff?: { t?: number | null; what?: string | null } | null;
    retention_devices?: { t: number; device: string | null; what: string | null }[] | null;
    frames?: { t: number; face: boolean | null; text: string | null; framing: string | null }[] | null;
    on_screen_text_style?: string | null;
    sound?: {
      music?: string | null;
      sound_effects?: string | null;
      voice?: string | null;
      notes?: string | null;
    } | null;
    ending?: {
      type?: string | null;
      last_line?: string | null;
      ask?: string | null;
      ask_text?: string | null;
      loops?: boolean | null;
    } | null;
    emotions?: string[] | null;
    structure?: string | null;
    notable?: string[] | null;
    [key: string]: unknown;
  };
  derived: {
    face_share?: number | null;
    face_in_first_3s?: boolean | null;
    text_share?: number | null;
    text_in_first_3s?: boolean | null;
    framing_changes?: number | null;
    beats?: number | null;
    beat_length_s?: number | null;
    roles?: Record<string, number> | null;
    turns?: number | null;
    turns_per_min?: number | null;
    devices_per_min?: number | null;
    promise_clear_s?: number | null;
    first_proof_s?: number | null;
    payoff_position?: number | null;
    [key: string]: unknown;
  };
}

export type StudyAdviceStatus = "backs" | "clashes" | "new" | "off_screen";

export interface StudyAdviceVerdict {
  pass: number;
  verdict: "pattern" | "hypothesis" | "not_seen" | (string & {});
  why: string | null;
  hypothesis: string | null;
}

export interface StudyAdviceItem {
  id: string;
  advice: string;
  quote: string | null;
  t: number | null;
  aspect: string | null;
  platform: "short_video" | "any_social" | "text_post" | "other" | (string & {});
  visible: "in_reel" | "off_screen" | (string & {});
  followed_here: "yes" | "no" | "not_applicable" | (string & {});
  followed_why: string | null;
  agrees: string[];
  contradicts: string[];
  status: StudyAdviceStatus | (string & {});
  reel?: string;
  verdict?: StudyAdviceVerdict | null;
}

export interface StudyAdvice {
  reel: string;
  made: string;
  teaches_p: number;
  teaches: boolean;
  items: StudyAdviceItem[];
  jev_tokens: number | null;
  extract: {
    model: string | null;
    seconds: number | null;
    cost_usd: number | null;
    attempts: number | null;
    left_out: string[];
  } | null;
}

export interface StudyPerformanceBelief {
  id: string;
  statement: string;
  applies_to?: string | null;
  rank?: StudyEntryRank;
  status?: StudyEntryStatus;
  better: { held: number; scored: number; reels: number; held_rate: number | null };
  worse: { held: number; scored: number; reels: number; held_rate: number | null };
  difference: number | null;
  verdict: "not enough data" | "goes with doing well" | "goes with doing worse" | "no difference";
}

export interface StudyPerformance {
  metric: StudyMetric;
  label: string;
  enough_reels: boolean;
  reels_with_metric: number;
  reels_scored: number;
  median: number | null;
  beliefs: StudyPerformanceBelief[];
  reels: {
    id: string;
    creator: string | null;
    value: number;
    side: "better" | "worse" | null;
    lead: number | null;
    hook_lead: number | null;
  }[];
  lead_by_side: { better: number | null; worse: number | null };
}

export interface StudyTally {
  wins: number;
  obvious: number;
  losses: number;
  shared_misses: number;
  cannot_tell: number;
}

export interface StudyPlaybookEntry {
  id: string;
  statement: string;
  applies_to: string;
  rank: StudyEntryRank;
  status: StudyEntryStatus;
  source: string | null;
  born_from: string | null;
  added: string | null;
  tally: StudyTally;
  checks: number;
  held_share: number | null;
  waiting?: boolean;
  technique?: string | null;
  merged_into?: string | null;
  family_of?: string[] | null;
  from_advice?: string | null;
}

export interface StudyPatternHistory {
  pass: number;
  what: "added" | "changed" | "dropped" | (string & {});
  was?: string;
  why?: string;
}

export interface StudyPattern {
  id: string;
  aspect: string;
  applies_to: string;
  statement: string;
  number: string;
  evidence: string[];
  against: string[];
  scope_reels: number;
  support: number;
  strength: "nearly all" | "most" | "about half" | (string & {});
  status: "active" | "dropped" | (string & {});
  added: string;
  pass: number;
  last_pass: number;
  history: StudyPatternHistory[];
}

export interface StudyNumberRow {
  id: string;
  label: string;
  unit: "s" | "%" | "" | (string & {});
  n: number;
  median: number | null;
  low: number | null;
  high: number | null;
  min: number | null;
  max: number | null;
}

export interface StudyNumbers {
  scope: string;
  reels: number;
  rows: StudyNumberRow[];
}

export interface StudyPass {
  n: number;
  at: string;
  reels: string[];
  attempts: number;
  left_out: string[];
  model: string | null;
  seconds: number | null;
  cost_usd: number | null;
  findings: { aspect: string; finding: string }[];
  kept: string[];
  changed: string[];
  new: string[];
  dropped: string[];
  hypotheses: string[];
  compress: {
    families: { id: string; statement: string; members: string[] }[];
    techniques: string[];
    kept: string[];
    left_out: string[];
    attempts: number | null;
    seconds: number | null;
    cost_usd: number | null;
  } | null;
}

export interface StudyRunning {
  pid: number;
  started: string;
}

export interface StudyWanted {
  format: string;
  waiting: string[];
  played: number;
  taken_apart: number;
  why: string;
}

export interface StudyPlaybook {
  version: number;
  updated: string | null;
  format: string;
  reels: number;
  formats: { format: string; reels: number }[];
  min_format_reels: number;
  proven: StudyPlaybookEntry[];
  patterns: StudyPattern[];
  dropped: StudyPattern[];
  confirmed: StudyPlaybookEntry[];
  testing: StudyPlaybookEntry[];
  techniques: StudyPlaybookEntry[];
  families: StudyPlaybookEntry[];
  wanted: StudyWanted[];
  numbers: StudyNumbers;
  numbers_all: StudyNumbers;
  choices: { label: string; counts: [string, number][]; reels: number }[];
  passes: StudyPass[];
  research: {
    due: boolean;
    new_reels: string[];
    every: number;
    reels: number;
    passes: number;
    wait_for: number;
    running: StudyRunning | null;
    aspects: [string, string][];
  };
  anatomy: { made: string[]; missing: string[]; running: StudyRunning | null };
  advice: {
    checked: number;
    missing: string[];
    teaching: { reel: string; teaches_p: number; items: StudyAdviceItem[] }[];
    items: StudyAdviceItem[];
    backing: Record<string, string[]>;
    leads_waiting: string[];
    running: StudyRunning | null;
  };
  writer_view: string;
  citable: string[];
}

export interface StudyStage {
  key: string;
  label: string;
  status: "pending" | "running" | "done" | "failed" | "skipped" | (string & {});
  done: number;
  total: number;
  started: string | null;
  ended: string | null;
}

export interface StudyJobRound {
  round: number;
  hook: boolean;
  t0: number;
  t1: number;
  book: "pending" | "running" | "done" | "failed";
  twin: "pending" | "running" | "done" | "failed";
  judge: "pending" | "running" | "done" | "failed";
  book_said: string | null;
  twin_said: string | null;
  actual_said: string | null;
  book_total: number | null;
  twin_total: number | null;
  lead: number | null;
}

/** The Instagram shortlist kept on a job (the game never sees any of it). */
export interface StudyJobMeta {
  creator?: string | null;
  creator_name?: string | null;
  creator_id?: string | null;
  verified?: boolean | null;
  account_type?: "personal" | "business" | "creator" | null;
  followers?: number | null;
  views?: number | null;
  likes?: number | null;
  comments?: number | null;
  shares?: number | null;
  reposts?: number | null;
  counts_hidden?: boolean | null;
  posted_at?: string | null;
  posted?: string | null;
  age_days?: number | null;
  views_per_day?: number | null;
  share_rate?: number | null;
  like_rate?: number | null;
  comment_rate?: number | null;
  views_per_follower?: number | null;
  language?: string | null;
  has_audio?: boolean | null;
  audio?: {
    kind: "original" | "music" | null;
    title?: string | null;
    artist?: string | null;
    reels_using_it?: number | null;
    trend_rank?: number | null;
  } | null;
  collab_with?: string[] | null;
  paid_partnership?: boolean | null;
  affiliate?: boolean | null;
  ai_label?: string | null;
  remixed?: boolean | null;
  from_template?: boolean | null;
  caption?: string | null;
  url?: string | null;
  format?: string | null;
  stats_fetched_at?: string | null;
}

export interface StudyStatsSnapshot {
  fetched_at: string;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  reposts: number | null;
  followers: number | null;
}

export interface StudyJobResult {
  lead: number | null;
  hook_lead: number | null;
  book_total: number | null;
  twin_total: number | null;
  movements: StudyMovement[];
  new_entries: { id: string; statement: string }[];
}

export interface StudyJob {
  id: string;
  created: string;
  status: StudyJobStatus;
  source?: { kind: "link" | "upload"; url?: string; shortcode?: string } | null;
  video: { original_name?: string; file: string; size: number; duration: number } | null;
  meta: StudyJobMeta;
  estimate: { rounds: number; calls: number; minutes: number; jev_requests?: number } | null;
  reel: string | null;
  pid: number | null;
  stage: string | null;
  stages: StudyStage[];
  rounds: StudyJobRound[];
  log: { t: string; text: string }[];
  error: string | null;
  result: StudyJobResult | null;
  calls_made: number;
  cost_usd: number;
  jev_requests?: number;
  jev_tokens?: number;
  jev_cost_usd?: number;
  stats_history?: StudyStatsSnapshot[];
  refreshing?: boolean;
  refresh_error?: string | null;
}

/** A row of GET /jobs: the job without `log` and `rounds`. */
export interface StudyJobRow extends Omit<StudyJob, "log" | "rounds"> {
  rounds_done: number;
}

export interface StudyQueue {
  worker: { running: boolean; pid: number | null };
  queued: number;
  waiting: number;
  playing: string | null;
  fetching: string[];
}

export interface StudyLinksResult {
  added: string[];
  skipped: { url: string; why: string }[];
}

export interface StudyJobDetailsRequest {
  creator?: string;
  views?: number | null;
  url?: string;
  format?: string;
  followers?: number | null;
}

// ---- Rules (the single rulebook) ----

export type RuleSource = "creator" | "channel_data" | "research" | "reel_study" | "template_reels" | "advice";
export type RuleStep = "script" | "hooks" | "retention" | "cast" | "storyboard" | "voices" | "sound" | "animation";

export interface RulePlacement {
  section: string;
  order: number;
  text: string;
}

export interface RuleSetting {
  key: string;
  value: number | boolean | string;
  step: RuleStep;
  label: string;
  unit: string;
}

export interface RuleCheck {
  engine: string; // "retention" (the Retention step's checks) or "measure" (a number the reel study measured)
  step: string;
  id: string;
  // retention checks
  kind?: string;
  params?: Record<string, unknown>;
  broken?: "fail" | "warn";
  confidence?: string;
  fix?: string;
  // measured checks: what is measured, how it passes, and what winning reels showed
  measure?: string;
  pass?: "at_least_low" | "at_most_high" | "within" | "is_true";
  unit?: string;
  row?: { low?: number; high?: number; median?: number; n?: number };
}

export type KindDimension = "format" | "production" | "language" | "genre" | "writer" | "goal";
export type KindFilter = Partial<Record<KindDimension, string>>; // one chosen value per dimension
export type RuleKinds = Partial<Record<KindDimension, string[]>>;

export type RuleStrength = "must" | "should" | "idea";

export interface Rule {
  id: string;
  title: string;
  source: RuleSource;
  evidence: string;
  kinds: RuleKinds;
  status: "active" | "retired";
  strength: RuleStrength;
  placements: RulePlacement[];
  settings: RuleSetting[];
  check: RuleCheck | null;
  history: { version: number; change: string; date?: string }[];
}

export interface RuleView extends Rule {
  steps: RuleStep[];
  state: "new" | "edited" | "retired" | "";
}

export interface RuleSection {
  prompt: string;
  step: RuleStep;
  title: string;
}

export interface RuleVersion {
  version: number;
  published_at: string;
  note: string;
  rules: number;
}

export interface RulesView {
  draft_version: number;
  published_version: number | null;
  published_at: string;
  changed: string[];
  steps: RuleStep[];
  sections: Record<string, RuleSection>;
  rules: RuleView[];
  versions: RuleVersion[];
  kind_values: Record<KindDimension, string[]>;
  open_proposals: number;
}

export interface RulePrompts {
  step: string;
  prompts: { name: string; text: string }[];
}

export interface Lesson { id: string; kind: string; aspect: string; applies_to: string; text: string; target: string; evidence: string; support: number }
export interface ProposalSetting { key: string; value: number | boolean | string; before: number | boolean | string | null; label: string; unit: string }
export interface ProposalCheck { measure: string; pass: string; row: { low?: number; high?: number; median?: number; n?: number } }
export interface Proposal {
  id: string;
  lesson: Lesson;
  action: "add" | "change" | "retire";
  target: string | null;
  target_title: string;
  before: { section: string; text: string }[];
  title: string;
  section: string | null;
  text: string;
  kinds: Record<string, string[]>;
  settings: ProposalSetting[];
  check: ProposalCheck | null;
  recommendation: "approve" | "reject";
  why: string;
  overturns_your_decision: boolean;
  status: "open" | "approved" | "rejected";
  made_at: string;
  came_back: string;
  steps: RuleStep[];
}
export interface LessonNote { lesson: Lesson; rule: string | null; rule_title: string; note: string }
export interface TrialSummary { id: string; story_id: string; story_title: string; part: number; proposals: string[]; status: "running" | "done" | "failed"; made_at: string; error: string | null }
export interface TrialSide { lines: { scene: string; speaker: string; text: string; beat: string }[]; duration: number; checks: RetentionCheck[] }
export interface Trial extends TrialSummary { current: TrialSide | null; with_proposals: TrialSide | null }
export interface ProposalsView {
  running: { id: string; step: string } | null;
  study_version: number | null;
  last_version: number | null;
  made_at: string;
  open: Proposal[];
  decided: Proposal[];
  covered: LessonNote[];
  no_step: LessonNote[];
  trials: TrialSummary[];
}
export interface ApproveProposalRequest { title?: string; text?: string; kinds?: Record<string, string[]> }
export interface StartTrialRequest { story_id: string; part: number; proposals: string[] }

export type ChannelEnding = "question" | "follow" | "reveal";

export interface ChannelInput {
  name: string;
  language: StoryLanguage;
  genre: string;
  topics: string[];
  audience: string;
  accounts: { instagram: string; youtube: string };
  defaults: {
    look: string | null;
    narrator: string | null;
    format: string;
    production: string;
    parts: 1 | 3;
    writer: "room" | "classic" | null;
    length_s: number | null;
    goal?: Goal;
  };
  offers?: Offer[];
  goals?: Partial<Record<Goal, GoalDefaults>>;
  endings: { instagram: ChannelEnding; youtube: ChannelEnding };
  finder: { search_words: string[]; seed_instagram: string[]; seed_youtube: string[]; weekly_cap: number };
}

export interface ChannelCreate extends ChannelInput {
  id: string;
}

export interface Channel extends ChannelCreate {
  stories: string[];
  created_at: string;
  updated_at: string;
}

export interface ChannelOptions {
  genres: string[];
}
