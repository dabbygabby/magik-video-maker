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
    | "playbook_marks"
    | "playbook_trial";
  label: string; // e.g. "Drawing Riya"
  status: TaskStatus;
  step: string; // what it is doing now, e.g. "Writing the character sheet", "Drawing", "Checking the drawing"
  created_at: string; // ISO timestamp
  finished_at: string | null;
  error: string | null;
  // the new library item, or the story whose step finished
  result: { kind: LibraryKind; id: string } | { kind: "story"; id: string; step: StepName } | PlaybookTaskResult | null;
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

export interface StorySummary {
  id: string; // also the work/ folder name; the bible lives in work/<id>-design/
  title: string;
  look: string;
  parts: number;
  language: StoryLanguage; // captions and voice language; script line fields keep their names
  origin: "studio" | "terminal"; // made here, or found in work/ from the command line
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
  source: { kind: "transcript"; transcript: string } | { kind: "brief"; brief: string };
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
  kind: "character" | "view" | "pose" | "prop" | "angle";
  id: string; // character id, prop id or angle name
  setting?: string | null; // angle: the setting it belongs to
  pose?: string | null; // pose: sitting | kneeling | lying
  pick?: string | null; // character: switch to this candidate version instead of redrawing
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
  beat: string; // hook | proof | turn | item | reveal | cta | ""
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
  checks: string[]; // rule problems; empty means every check passes
  scenes: ScriptScene[];
}

export interface StoryScript {
  title: string;
  logline: string;
  parts: ScriptPart[];
  playbook_version?: number | null; // the published playbook the script was written with
  hooks_playbook_version?: number | null; // and the one the hooks and CTA were rewritten with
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
}

// ---------------------------------------------------------------- voices and sound (slice 5)

/** A voice that can read lines: a library voice item (its ElevenLabs voice ID and a sample to play). */
export interface VoiceRef {
  library_id: string;
  voice_id: string; // ElevenLabs voice ID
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
  scene: string;
  line: number;
  type: string; // whoosh | pop | riser | ding | glitch | impact
  text: string; // the line's Hinglish
}

export interface SoundPart {
  part: number;
  title: string;
  audio: string | null; // the part's final mix (audio.wav?v=<mtime>); null before it is mixed
  slots: SoundSlot[]; // ambience per scene, then the script's sound effects
  hits: HitLine[];
}

/** GET /api/stories/{id}/sound */
export interface StorySound {
  planned: boolean; // the sound step has run its plan
  music: SoundSlot | null; // one music bed for every part (the series sounds like one series)
  hits: SoundSlot[]; // one slot per hit type in use: the story's hit palette
  parts: SoundPart[];
  mix_stale: boolean; // a pick changed since the parts were mixed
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
}

export interface StoryboardProp extends FrameBox {
  id: string;
  src: string; // SVG URL
}

export interface ShotCamera {
  type: string; // static | slow_push_in | pull_out | pan_left ...
  from: number; // zoom at the start of the shot (1 = the whole frame)
  to: number; // zoom at the end
  focus_x: number; // zoom centre, 0-1 of the frame width
  focus_y: number; // 0-1 of the frame height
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
  transition_in: string; // cut | continuous | dip_to_black | ...
  camera: ShotCamera;
  set: string | null; // the set angle's SVG URL: 1296x2304, the frame is its centre 1080x1920 (offset 108, 192)
  actors: StoryboardActor[]; // back to front
  props: StoryboardProp[]; // props standing in the set (held ones are listed in `held`)
  held: string[]; // e.g. "Rakesh Verma holds phone"
  beat: string; // what happens in the shot, in the planner's words
  lines: { speaker: string; hinglish: string }[]; // spoken during the shot
}

export interface StoryboardPart {
  part: number;
  title: string;
  duration: number | null;
  audio: string | null; // the part's mix (or its voice track before the mix), to play along; null while estimated
  estimated: boolean; // planned on line times estimated from the script; Voices re-times it to the real voice
  shots: StoryboardShot[]; // empty until the part is planned
  playbook_version: number | null; // the published playbook it was planned with; null when planned without one
  checks: RetentionCheck[]; // the playbook's picture numbers, estimated from the plan (advice)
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
  checks: RetentionCheck[]; // the playbook's picture numbers: changes measured on the animation, faces from the plan
}

/** GET /api/stories/{id}/animation */
export interface StoryAnimation {
  parts: AnimationPart[];
}

// ---------------------------------------------------------------------------- script improvements

export type PlaybookKind = "proven" | "pattern" | "confirmed" | "number" | "technique" | "hypothesis";
export type PlaybookMark = "fits" | "covered" | "not_applicable" | "clashes";

/** Result of a playbook task: "marks", or the trial's id. */
export interface PlaybookTaskResult {
  kind: "playbook";
  id: string;
}

export interface NumberRow {
  median: number;
  low: number;
  high: number;
  min: number;
  max: number;
  n: number;
}

export interface PlaybookItem {
  id: string;
  kind: PlaybookKind;
  aspect?: string;
  applies_to?: string;
  text: string;
  target?: string;
  evidence?: string;
  unit?: string | null;
  all?: NumberRow | null;
  by_format?: Record<string, NumberRow>;
  by_language?: Record<string, NumberRow>;
  mark?: PlaybookMark | null;
  reason?: string;
  marked_by?: "claude" | "you" | null;
  on?: boolean;
  on_by?: "claude" | "you" | null;
  changed?: boolean;
}

export interface PlaybookSource {
  exported_at?: string | null;
  playbook_version?: number | null;
  rulebook_version?: number | null;
  reels?: number;
  formats?: Record<string, number>;
  languages?: Record<string, number>;
  number_languages?: string[];
}

export interface PlaybookVersionSummary {
  version: number;
  published_at: string;
  note?: string;
  items_on: number;
  source: PlaybookSource;
}

export interface PlaybookVersion {
  version: number;
  published_at: string;
  note?: string;
  source: PlaybookSource;
  items: PlaybookItem[];
}

export interface PlaybookTrialSummary {
  id: string;
  story: string;
  title: string;
  part: number;
  language: string;
  playbook_version: number | null;
  created_at: string | null;
}

export interface PlaybookCounts {
  fits: number;
  covered: number;
  not_applicable: number;
  clashes: number;
  unmarked: number;
  on: number;
}

/** GET /api/script-improvements */
export interface ScriptImprovements {
  source?: PlaybookSource | null;
  fetched_at?: string | null;
  marked_at?: string | null;
  items: PlaybookItem[];
  counts: PlaybookCounts;
  versions: PlaybookVersionSummary[];
  current?: number | null;
  running?: Task | null;
  trials: PlaybookTrialSummary[];
}

export interface TrialSide {
  part: ScriptPart;
  duration: number;
  checks: RetentionCheck[];
  playbook_checks: RetentionCheck[];
}

export interface PlaybookTrial {
  id: string;
  story: string;
  title: string;
  part: number;
  language: string;
  playbook_version: number | null;
  created_at: string | null;
  with_playbook: TrialSide;
  without_playbook: TrialSide;
}

export interface SetPlaybookItemRequest {
  on?: boolean | null;
  mark?: PlaybookMark | null;
}

export interface PublishPlaybookRequest {
  note?: string;
}

export interface PlaybookTrialRequest {
  story_id: string;
  part?: number;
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

export interface StudyScriptRequest {
  material: string;
  language: "english" | "hindi" | "hinglish";
  seconds: number;
  format: "auto" | StudyFormat | (string & {});
  production: "any" | "talking head" | "2D animation" | "screen recording" | "b-roll and voiceover" | (string & {});
  audience: string;
  notes: string;
}

export interface StudyScriptBeat {
  t0: number;
  t1: number;
  job: StudyRoundJob | (string & {});
  said: string;
  said_roman: string;
  on_screen: string;
  picture: string;
  camera: string;
  sound: string;
  delivery: string;
  note: string;
  rules: string[];
}

export interface StudyScriptDoc {
  title: string;
  logline: string;
  cover_text: string;
  beats: StudyScriptBeat[];
  rules_followed: { id: string; how: string }[];
  rules_not_followed: { id: string; why: string }[];
  director_notes: string;
}

export interface StudyScriptMetrics {
  beats: number;
  words: number;
  seconds: number;
  spoken_seconds: number;
  words_per_second: number;
  first_words: string;
  rules_cited: Record<string, number>;
  jobs: Record<string, number>;
  problems: string[];
}

export interface StudyScriptCheck {
  id: string;
  label: string;
  script: string;
  winners: string;
  ok: boolean;
  verdict:
    | "in line"
    | "lower than most winners"
    | "higher than most winners"
    | "later than most winners"
    | "fewer than most winners"
    | "none in the script"
    | (string & {});
}

export interface StudyScriptVersion {
  version: number;
  created: string;
  status: "writing" | "done" | "failed";
  request: StudyScriptRequest & { id?: string; created?: string; title?: string };
  rulebook_version: number;
  rulebook_active: number;
  rulebook_rules: string[];
  playbook_version?: number | null;
  playbook_reels?: number | null;
  playbook_patterns?: string[] | null;
  model: string | null;
  with_rules: StudyScriptDoc | null;
  without_rules: StudyScriptDoc | null;
  metrics: { with_rules: StudyScriptMetrics | null; without_rules: StudyScriptMetrics | null };
  checks?: {
    scope: string;
    reels: number;
    pace_note: string | null;
    with_rules: StudyScriptCheck[] | null;
    without_rules: StudyScriptCheck[] | null;
    retry: {
      missed_before: string[];
      missed_after: string[] | null;
      problems_after: string[];
      kept: "rewrite" | "first";
    } | null;
  } | null;
  error: string | null;
  seconds: number | null;
  cost_usd: number | null;
  pid: number | null;
}

export interface StudyScript {
  request: StudyScriptRequest & { id: string; created: string; title: string };
  versions: StudyScriptVersion[];
}

export interface StudyScriptRow {
  id: string;
  created: string;
  title: string;
  language: string;
  seconds: number;
  format: string;
  versions: number;
  latest: { version: number; status: "writing" | "done" | "failed"; rulebook_version: number } | null;
}

// ---- Rules (the single rulebook) ----

export type RuleSource = "creator" | "channel_data" | "research" | "reel_study";
export type RuleStep = "script" | "hooks" | "retention" | "storyboard" | "voices" | "sound" | "animation";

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
  engine: string;
  step: string;
  id: string;
  kind: string;
  params: Record<string, unknown>;
  broken: "fail" | "warn";
  confidence: string;
  fix: string;
}

export interface Rule {
  id: string;
  title: string;
  source: RuleSource;
  evidence: string;
  kinds: Record<string, string[]>;
  status: "active" | "retired";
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

export interface PlaybookRule {
  id: string;
  kind: string;
  text: string;
  target: string;
  steps: RuleStep[];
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
  playbook: { version: number | null; items: PlaybookRule[] };
}

export interface RulePrompts {
  step: string;
  prompts: { name: string; text: string }[];
}
