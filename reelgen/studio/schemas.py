"""Pydantic models for the studio API (mirror of the TypeScript contract in studio/)."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

LibraryKind = Literal["cast", "sets", "props", "looks", "voices", "sounds"]

KINDS: tuple[str, ...] = ("cast", "sets", "props", "looks", "voices", "sounds")
KIND_LABELS: dict[str, str] = {
    "cast": "Cast",
    "sets": "Sets",
    "props": "Props",
    "looks": "Looks",
    "voices": "Voices",
    "sounds": "Sounds",
}


class Usage(BaseModel):
    job: str
    story: str
    part: int | None = None
    date: str
    rendered: bool


class MediaRef(BaseModel):
    label: str
    src: str


class Fact(BaseModel):
    label: str
    value: str


class LibraryItem(BaseModel):
    kind: LibraryKind
    id: str
    name: str
    look: str | None = None
    summary: str = ""
    tags: list[str] = Field(default_factory=list)
    preview: str | None = None
    audio: str | None = None
    gallery: list[MediaRef] = Field(default_factory=list)
    palette: list[str] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    origin: str = ""
    used_in: list[Usage] = Field(default_factory=list)
    uses: int = 0
    last_used: str | None = None
    source: Literal["story", "studio"] = "story"
    derived_from: str | None = None
    retired: bool = False
    status: Literal["draft", "ready"] | None = None   # looks made in the studio: a draft waits for approval


class KindSummary(BaseModel):
    kind: LibraryKind
    label: str
    count: int


class LookRef(BaseModel):
    id: str
    name: str
    status: Literal["draft", "ready"] | None = None   # a studio look's review state; None for a built-in look


class LibrarySummary(BaseModel):
    kinds: list[KindSummary]
    looks: list[LookRef]
    harvested_at: str | None = None


class ItemPatch(BaseModel):
    name: str | None = None
    summary: str | None = None
    tags: list[str] | None = None
    retired: bool | None = None


TaskStatus = Literal["queued", "running", "done", "failed"]


class TaskResult(BaseModel):
    kind: LibraryKind
    id: str


StepName = Literal["source", "bible", "outline", "script", "hooks", "retention", "cast", "kit", "storyboard", "voices", "sound",
                   "animate"]
StepStatus = Literal["not_started", "running", "review", "approved", "failed", "stale"]


class StoryTaskResult(BaseModel):
    kind: Literal["story"]
    id: str
    step: StepName


class MakeTaskResult(BaseModel):
    kind: Literal["make"]
    id: str
    status: Literal["done", "failed", "stopped"]
    failed: list[str] = []


class RulesTaskResult(BaseModel):
    kind: Literal["rules"]
    id: str          # "proposals", or the trial's id (decision 0022)


class PlanTaskResult(BaseModel):
    kind: Literal["plan"]
    id: str          # the channel
    week: str


class VariantTaskResult(BaseModel):
    kind: Literal["variant", "render"]
    id: str                   # the story
    part: int
    variant: int | None = None


class ScoreboardTaskResult(BaseModel):
    channel: str | None = None
    read_id: str | None = None
    reels: int | None = None
    videos: int | None = None


class Task(BaseModel):
    id: str
    action: Literal["draw_character", "redraw_character", "story_bible", "story_outline", "story_script", "story_hooks", "story_polish",
                    "story_cast", "story_kit", "story_voices", "story_sound", "story_retention",
                    "story_storyboard", "story_animate", "story_variant", "story_render", "design_voice", "make_look", "recreate_look", "trace_look",
                    "rules_proposals", "rules_trial", "character_test", "weekly_plan", "weekly_plan_replace",
                    "scoreboard_read", "scoreboard_youtube", "scoreboard_template", "story_make", "story_cast_early", "story_prepare", "wave_drive", "wave_new", "wave_make",
                    "templates_add", "template_reread", "story_readback"]
    label: str
    status: TaskStatus
    step: str
    created_at: str
    finished_at: str | None = None
    error: str | None = None
    result: TaskResult | StoryTaskResult | MakeTaskResult | RulesTaskResult | VariantTaskResult | PlanTaskResult | ScoreboardTaskResult | None = None


class DrawCharacterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    look: str
    brief: str = Field(min_length=10, max_length=2000)


class RedrawCharacterRequest(BaseModel):
    note: str = Field(min_length=3, max_length=1000)
    look: str


class LookImage(BaseModel):
    filename: str = Field(min_length=1, max_length=120)
    content_base64: str = Field(min_length=10, max_length=7_000_000)   # PNG / JPEG / WebP, up to ~5 MB


class NewLookRequest(BaseModel):
    """POST /api/library/looks: a new look from a description and reference screenshots (drafted, then approved)."""
    name: str = Field(min_length=2, max_length=40)
    description: str = Field(min_length=10, max_length=3000)
    images: list[LookImage] = Field(default_factory=list, max_length=6)
    links: list[str] = Field(default_factory=list, max_length=3)   # Instagram reel links (decision 0029)


class SetLookFramesRequest(BaseModel):
    """POST /api/library/looks/{id}/frames: learn the look from these candidate frames instead."""
    picked: list[str] = Field(min_length=1, max_length=8)


class LookSourceLink(BaseModel):
    url: str
    code: str
    status: Literal["pending", "fetched", "failed"] = "pending"
    error: str | None = None


class LookSourceFrame(BaseModel):
    file: str          # its id (path in the look folder), what SetLookFramesRequest names
    src: str           # image url
    reel: str          # the reel's shortcode
    t: float           # seconds into that reel
    picked: bool


class LookMotion(BaseModel):
    reels: int
    seconds: float
    cuts_per_10s: float
    avg_shot_s: float
    zooms_per_10s: float
    pans_per_10s: float
    camera_move_share: float
    still_share: float


class LookApplied(BaseModel):
    label: str
    value: str


class LookSource(BaseModel):
    """GET /api/library/looks/{id}/source: the reels a look was learnt from, their frames and measured movement."""
    links: list[LookSourceLink] = Field(default_factory=list)
    frames: list[LookSourceFrame] = Field(default_factory=list)
    motion: LookMotion | None = None
    applied: list[LookApplied] = Field(default_factory=list)   # what reels made in this look use (look_motion.py)
    can_swap: bool = False


class RedoLookRequest(BaseModel):
    note: str = Field(min_length=3, max_length=1000)


class RecreationScore(BaseModel):
    layer: str            # framing | characters | shading | colour | light | backgrounds | titles
    score: float          # 0-10
    note: str = ""


class RecreationCheck(BaseModel):
    item: str             # sharp_corners | stiff | expression | invented | simplified | proportions | gaps
    ok: bool
    note: str = ""


class RecreationRegion(BaseModel):
    """One part of the picture refined in close-up (face, hands, title...)."""
    id: str
    what: str = ""
    reference: str                          # close-up of the reference (PNG url)
    ours: str                               # the same area of our drawing after this round (PNG url)
    before: float | None = None             # close-up score before this round's pass
    score: float | None = None              # close-up score after it (None when the check failed)
    checklist: list[RecreationCheck] = Field(default_factory=list)
    differences: list[str] = Field(default_factory=list)


class RecreationRound(BaseModel):
    n: int                                  # 1-based
    kind: Literal["whole", "detail"] = "whole"   # whole: the picture laid out or re-laid; detail: parts refined in close-up
    regions: list[RecreationRegion] = Field(default_factory=list)   # detail rounds: the parts worked on
    checklist: list[RecreationCheck] = Field(default_factory=list)  # the critic's checklist over the whole picture
    diff: str | None = None                 # where the two pictures differ most (heat map PNG url)
    render: str                             # the recreation alone (PNG url)
    compare: str                            # reference | recreation side by side (PNG url)
    svg: str                                # the SVG's url
    overall: float | None = None            # the critic's 0-10; None when the critique failed
    verdict: str = ""                       # match | close | off
    scores: list[RecreationScore] = Field(default_factory=list)
    differences: list[str] = Field(default_factory=list)   # what is still off, most damaging first
    keep: list[str] = Field(default_factory=list)
    note: str | None = None                 # the creator's note that asked for this round
    notes: str = ""                         # the illustrator's own remark on the round


class LookLayer(BaseModel):
    name: str             # framing | characters | shading | colour | light | backgrounds | titles | motion
    findings: list[str] = Field(default_factory=list)


class LookRecreation(BaseModel):
    """GET /api/library/looks/{id}/recreation: the look learned by recreating one reference screenshot."""
    stage: Literal["none", "review", "approved"] = "none"   # none: not recreated yet (a look with no screenshots stays here)
    reference: str | None = None            # the picked screenshot cropped to its artwork (PNG url)
    why: str = ""                           # why this screenshot was picked
    summary: str = ""                       # what makes the look itself
    layers: list[LookLayer] = Field(default_factory=list)
    palette: list[str] = Field(default_factory=list)
    must_capture: list[str] = Field(default_factory=list)
    absent: list[str] = Field(default_factory=list)        # what this look does not have
    rounds: list[RecreationRound] = Field(default_factory=list)   # oldest first
    best_round: int | None = None           # highest overall so far
    approved_round: int | None = None


class RecreateLookRequest(BaseModel):
    """POST /api/library/looks/{id}/recreate: the first run analyses and recreates (up to look_recreate_rounds rounds);
    later runs add one round, guided by the note (or by the last critique when there is none)."""
    note: str | None = Field(default=None, max_length=1000)


class ApproveRecreationRequest(BaseModel):
    round: int = Field(ge=1)


class TracedRef(BaseModel):
    """One reference screenshot of a look, before and after the phone app's interface was repainted."""
    n: int                                  # 1-based
    original: str                           # url
    clean: str | None = None                # url; None until cleaned
    repainted: float = 0.0                  # share of the art that was repainted, 0-1
    textfree: str | None = None             # url of the picture with its lettering repainted away; None when it had none
    lettering: float = 0.0                  # share of the picture that was lettering, 0-1


class TracedPart(BaseModel):
    id: str
    name: str
    kind: str                               # one of reelgen.looktrace.PART_KINDS


class TracedType(BaseModel):
    """A block of lettering recorded as type: what it says and the font that sets it closest."""
    text: str = ""
    font: str | None = None                 # "Montserrat 500", None when no font was picked
    match: str | None = None                # good | fair | poor: how close the font is to the lettering
    score: float | None = None              # ink overlap with the lettering, 0-1
    fill: str | None = None                 # letter colour, #rrggbb
    outline: str | None = None              # outline colour, #rrggbb


class TracedSubject(BaseModel):
    """One thing cut out of a reference (a character, a prop, a block of type, the background) and traced."""
    id: str                                 # unique in the look, e.g. "r1-presenter"
    ref: int                                # which screenshot it comes from
    name: str
    kind: str                               # character | prop | type | background
    crop: str                               # the cleaned original, cut out (PNG url)
    tidy: str | None = None                 # the traced, tidied drawing (PNG url); None for type and background
    svg: str | None = None                  # its SVG url
    compare: str | None = None              # crop | tidy side by side (PNG url)
    parts_sheet: str | None = None          # every part alone (PNG url)
    parts: list[TracedPart] = Field(default_factory=list)
    paths: int | None = None                # shapes in the tidy drawing
    diff: float | None = None               # mean pixel difference to the crop, 0-1 (lower is closer)
    error: str | None = None                # why this subject could not be traced, when it failed
    before: str | None = None               # the trace before its hidden areas were filled (PNG url); None if nothing was hidden
    hidden: float | None = None             # share of the subject that stood behind something else, 0-1
    hidden_line: str | None = None          # "28% was behind the balloon and the gas tank"
    flag: str | None = None                 # why to pick another screenshot for this subject (too hidden), else None
    guessed: int | None = None              # shapes in the drawing that continue under what was in front
    held_by: str | None = None              # id of the character holding this prop
    type: TracedType | None = None          # for a block of lettering
    clean: str | None = None                # the character redrawn with clean shapes (PNG url); None until redrawn
    clean_shapes: int | None = None         # how many clean shapes it took


class LookTrace(BaseModel):
    """GET /api/library/looks/{id}/trace: the look learned by tracing its reference screenshots."""
    stage: Literal["none", "review", "approved"] = "none"
    cast: bool = False                      # stories in this look build their characters from these drawings
    can_cast: bool = False                  # at least one traced character is whole enough to build from
    cast_note: str | None = None            # why it cannot, when it cannot
    cast_faces: list[str] = Field(default_factory=list)   # names of the characters whose face new ones are built on
    refs: list[TracedRef] = Field(default_factory=list)
    subjects: list[TracedSubject] = Field(default_factory=list)
    traced_at: str | None = None


class AddVoiceRequest(BaseModel):
    voice_id: str = Field(min_length=10, max_length=40, pattern=r"^[A-Za-z0-9]+$")
    text: str | None = None


class VoiceSampleRequest(BaseModel):
    text: str = Field(min_length=3, max_length=500)


class FreesoundHit(BaseModel):
    id: int
    name: str
    username: str
    license: str
    duration: float
    preview: str
    tags: list[str] = Field(default_factory=list)
    in_library: bool = False


class FreesoundSearch(BaseModel):
    count: int
    results: list[FreesoundHit]


class AddSoundRequest(BaseModel):
    freesound_id: int
    query: str | None = None
    role: str | None = None


# ---------------------------------------------------------------------------------------- stories (slice 3)


class StepState(BaseModel):
    name: StepName
    label: str
    status: StepStatus
    task_id: str | None = None
    error: str | None = None
    note: str | None = None
    updated_at: str | None = None
    approved_at: str | None = None
    approved_by: str | None = None     # "run" when the unattended run made and approved it


class StorySource(BaseModel):
    kind: Literal["transcript", "brief"]
    transcript: str | None = None
    brief: str | None = None
    excerpt: str = ""
    words: int = 0


StoryLanguage = Literal["hinglish", "english", "hindi"]
StoryMechanic = Literal["none", "spot_it", "pov_choice", "comments_decide", "guess"]
StoryFormat = Literal["list", "story", "explainer", "demo", "skit", "opinion", "news", "other"]
StoryProduction = Literal["animation", "talking_head", "voiceover_broll", "screen_recording", "acted_skit",
                          "text_only", "mixed"]


class AskChoice(BaseModel):
    """One ask a reel makes (reelgen/asks.py): a send line or a comment-keyword ask, in the middle or at the end."""
    kind: Literal["send", "keyword"]
    at: Literal["middle", "end"]
    offer: str | None = None       # keyword asks: the channel offer's id (None: the channel's first)


StoryGoal = Literal["story", "educate", "sell"]
StoryPace = Literal["fast", "measured"]


class ReelChoicesRequest(BaseModel):
    """Change a story's goal, asks and pace; fields left None stay as they are."""
    goal: StoryGoal | None = None
    asks: list[AskChoice] | Literal["writer"] | None = None
    pace: Literal["fast", "measured", "default"] | None = None    # "default" clears the story's own pace


class StorySummary(BaseModel):
    id: str
    title: str
    look: str
    parts: int
    language: StoryLanguage = "hinglish"
    length_s: int | None = None      # the creator's length in seconds; None: Claude decides (decision 0023)
    length_chosen: int | None = None  # when Claude decides: the length the script chose (None before the script)
    writer: Literal["room", "classic"] = "classic"   # room: the writers' room (decision 0024); classic: one call
    telling: str = ""
    cast_from: str | None = None     # the story whose cast and sets this one started from (decision 0025)
    format: str = "story"
    production: str = "animation"
    channel: str | None = None       # the channel this story belongs to (library/channels)
    mechanic: StoryMechanic = "none"  # the story's mechanic (spot it, POV choice, ...); "none" for older stories
    from_templates: bool = False     # written on a winning reel's skeleton (docs/templates.md)
    template: str | None = None      # the one template the creator forced
    quick: bool = False              # starts from a ready world: prepared when the script is approved, made fast
    prep_status: Literal["queued", "running", "done", "failed", "skipped"] | None = None   # that preparation
    genre: str | None = None         # the channel's genre (None without a channel)
    goal: str = "story"              # story | educate | sell (reelgen/asks.py)
    asks: list[dict] | Literal["writer"] = "writer"   # as stored (a snapshot with keyword / gives), or the writer's own
    pace: str | None = None          # the story's own pace choice (None: its goal's default)
    pace_now: str = "measured"       # the pace its steps use
    origin: Literal["studio", "terminal"]
    current: StepName
    current_status: StepStatus
    updated_at: str
    steps: list[StepState]


class Story(StorySummary):
    source: StorySource


class TranscriptSource(BaseModel):
    kind: Literal["transcript"]
    transcript: str


class BriefSource(BaseModel):
    kind: Literal["brief"]
    brief: str


class CreateStoryRequest(BaseModel):
    title: str = ""
    look: str
    parts: Literal[1, 3]
    language: StoryLanguage = "hinglish"
    length_s: int | None = Field(default=None, ge=15, le=180)   # seconds; None: Claude decides
    format: StoryFormat = "story"
    production: StoryProduction = "animation"
    telling: str = Field(default="", max_length=4000)   # the creator's rough telling (decision 0024)
    writer: Literal["room", "classic"] | None = None    # None: the writers' room for one part, classic for a series
    cast_from: str | None = None    # start from this story's cast and sets, drawings and all (decision 0025)
    channel: str | None = None      # the channel it belongs to (the frontend pre-fills the rest from it)
    from_templates: bool | None = None   # None: on when a room story's channel has templates
    template: str | None = None          # force one template id
    mechanic: StoryMechanic = "none"
    goal: StoryGoal | None = None                       # None: the channel's default goal, else story
    asks: list[AskChoice] | Literal["writer"] | None = None   # None: the channel's default for that goal
    pace: StoryPace | None = None                       # None: the goal's default
    source: TranscriptSource | BriefSource = Field(discriminator="kind")


class SourceFile(BaseModel):
    path: str
    name: str
    size: int
    modified: str
    video: str | None = None


class UploadTranscriptRequest(BaseModel):
    filename: str
    content: str


class DrawingRef(BaseModel):
    """One picture of a story's design kit that can be redrawn on its own."""
    kind: Literal["character", "view", "pose", "prop", "angle", "drag", "height"]
    id: str  # character id (or "all" for kind drag), prop id or angle name
    setting: str | None = None  # angle: the setting it belongs to
    pose: str | None = None  # pose: sitting | kneeling | lying
    pick: str | None = None  # character: use this candidate of its line-up instead of drawing again
    view: str | None = None  # view: three_quarter | side | back, or "all" (draw the ones missing; decision 0030)
    height: str | None = None  # low | high: a character's drawing from below/above (kind height) or a set angle's (kind angle; decision 0041)


class SceneRef(BaseModel):
    """Voices step: voice one scene again."""
    kind: Literal["scene"]
    part: int
    id: str


class MixRef(BaseModel):
    """Sound step: mix every part again with the current picks."""
    kind: Literal["mix"]


class FixesRef(BaseModel):
    """Retention check: apply these suggested rewrites to the script and check again."""
    kind: Literal["fixes"]
    ids: list[str]


class ShotRef(BaseModel):
    """Storyboard: plan one shot again with a note."""
    kind: Literal["shot"]
    part: int
    id: str


class PartRef(BaseModel):
    """Storyboard: plan one part again."""
    kind: Literal["part"]
    part: int


class RunStepRequest(BaseModel):
    note: str | None = None
    item: DrawingRef | SceneRef | MixRef | FixesRef | ShotRef | PartRef | None = Field(default=None, discriminator="kind")


class BibleCharacter(BaseModel):
    id: str
    name: str
    role: str
    age: str
    look: str
    outfit: str
    palette: list[str] = Field(default_factory=list)
    personality: str
    library_id: str | None = None
    preview: str | None = None


class BibleSetting(BaseModel):
    id: str
    name: str
    description: str


class StoryBible(BaseModel):
    title: str
    logline: str
    genre: str
    mood: str
    characters: list[BibleCharacter]
    settings: list[BibleSetting]


class SwapCharacterRequest(BaseModel):
    library_id: str


class ScriptLine(BaseModel):
    index: int
    beat: str = ""
    speaker: str
    hinglish: str
    devanagari: str
    delivery: str = ""
    picture: str = ""
    before: str | None = None


class ScriptScene(BaseModel):
    id: str
    place: str
    characters: list[str] = Field(default_factory=list)
    lines: list[ScriptLine]


class ScriptHud(BaseModel):
    label: str
    total: int


class ScriptPlan(BaseModel):
    promise: str = ""
    value: str = ""
    pull: str = ""
    rehooks: list[str] = Field(default_factory=list)


class ScriptPart(BaseModel):
    part: int
    title: str
    hook_text: str | None = None
    cta_text: str | None = None
    cta_kind: str | None = None
    send_to: str = ""
    send_reason: str = ""
    takeaway: str = ""
    hud: ScriptHud | None = None
    cliffhanger: str = ""
    words: int
    seconds: int
    target_seconds: int | None = None   # the length this part was written for (Claude's choice or the creator's)
    seconds_why: str = ""               # why Claude chose that length (decision 0023)
    plan: ScriptPlan | None = None       # what keeps a viewer watching, planned before the lines
    checks: list[str] = Field(default_factory=list)
    scenes: list[ScriptScene]


class HookLine(BaseModel):
    speaker: str
    hinglish: str


class HookVariant(BaseModel):
    index: int
    angle: str  # pain | number | question | surprise | claim ("" for a hooks.json written before variants)
    opening: list[HookLine]
    hook_text: str
    why: str = ""
    advice: list[str] = Field(default_factory=list)  # "should" rules this hook doesn't meet


class HookPart(BaseModel):
    part: int
    main: int  # the variant the story is built on
    claude_main: int  # the variant Claude would post first
    variants: list[HookVariant]


class StoryHooks(BaseModel):
    parts: list[HookPart]


class HookOpeningLine(BaseModel):
    hinglish: str
    devanagari: str = ""  # keeps the old line's Devanagari when empty


class HookVariantEdit(BaseModel):
    opening: list[HookOpeningLine] | None = None
    hook_text: str | None = None


class HookMain(BaseModel):
    index: int


class OutlineAngle(BaseModel):
    title: str
    logline: str
    who: str
    want: str
    what_goes_wrong: str
    turns: list[str]
    payoff: str
    ending: str


class StoryOutline(BaseModel):
    angles: list[OutlineAngle]
    chosen: int
    edited: str | None = None
    recommended: int = 0
    why: str = ""


class OutlineChoice(BaseModel):
    chosen: int
    edited: str | None = None


class RoomFact(BaseModel):
    fact: str
    source: str = ""
    use: str = ""


class IdeaPull(BaseModel):
    level: Literal["everyone", "most", "niche"]
    why: str = ""


class RoomTake(BaseModel):
    title: str
    angle: str = ""
    tone: str = ""
    story: str
    point: str = ""
    value: str = ""
    send_to: str = ""
    uses: list[str] = Field(default_factory=list)
    shape: str = ""
    template: str | None = None       # on templates: the template this take follows
    template_name: str | None = None
    map: str | None = None            # how the story fills the template's skeleton
    pull: "IdeaPull | None" = None     # who in the audience wants this (the loop, docs/kallaway-methods.md phase 5)


class RoomTemplateFit(BaseModel):
    id: str
    why: str = ""


class RoomModelReel(BaseModel):
    reel: str = ""
    mode: str | None = None           # "template" when written on templates
    templates: list[str] = Field(default_factory=list)
    fit: list[RoomTemplateFit] = Field(default_factory=list)
    why: str = ""
    format: str = ""
    language: str = ""
    views: int = 0
    duration: float = 0.0
    structure: str = ""


class RoomViewerRead(BaseModel):
    score: int
    swiped_at: int | None = None
    remember: str = ""
    send_to: str = ""
    biggest_fix: str = ""
    confusing: list[str] = Field(default_factory=list)


class RoomRound(BaseModel):
    round: int
    mean: float
    swiped: bool
    passed: bool
    hold_up: str


class RoomRating(BaseModel):
    at: str
    rating: Literal["keep", "meh", "bad"]
    why: str = ""
    round: int | None = None
    title: str = ""


class StoryRoom(BaseModel):
    """The writers' room of a story (decision 0024): what the research found, the model reel, the three takes and
    which one is chosen, the judged rounds of the script and the creator's ratings."""
    facts: list[RoomFact] = Field(default_factory=list)
    situations: list[str] = Field(default_factory=list)
    terms: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    model: RoomModelReel | None = None
    takes: list[RoomTake] = Field(default_factory=list)
    recommended: int = 0
    why: str = ""
    chosen: int | None = None
    edited: str | None = None
    rounds: list[RoomRound] = Field(default_factory=list)
    best: int | None = None
    viewers: list[RoomViewerRead] = Field(default_factory=list)
    vs_winner: str = ""
    hold_up: str = ""
    fixes: list[str] = Field(default_factory=list)
    ratings: list[RoomRating] = Field(default_factory=list)


class TakeChoice(BaseModel):
    chosen: int
    edited: str | None = None


class RatingRequest(BaseModel):
    rating: Literal["keep", "meh", "bad"]
    why: str = Field(default="", max_length=500)


class StoryScript(BaseModel):
    title: str
    logline: str
    parts: list[ScriptPart]
    editor: dict | None = None    # the story editor's verdict: {passed, rounds, verdict, history}
    advice: list[dict] | None = None   # "should" rule problems: [{rule, title, problem}]
    rulebook_version: int | None = None        # the published rulebook the script was written with
    hooks_rulebook_version: int | None = None  # and the one the hooks and CTA were rewritten with


class LineEdit(BaseModel):
    part: int
    scene: str
    line: int
    hinglish: str
    devanagari: str
    delivery: str | None = None
    beat: str | None = None


# ---------------------------------------------------------------------------------------- design (slice 4)


class Drawing(BaseModel):
    ref: DrawingRef
    label: str  # "Front", "Three-quarter", "Sitting", "Wide", or the prop's name
    src: str | None = None  # /files/work/...?v=<mtime>; None when planned but not drawn (or it failed)
    brief: str | None = None  # what was asked for (kit pictures); None for the cast's front drawings
    from_library: bool = False  # copied from a library item rather than drawn for this story
    joints: str | None = None  # a side view: "Walks with joints", or why it walks as a drawing (decision 0033)


class CastCandidate(BaseModel):
    """One candidate of a character built from a look's own traced drawings."""
    id: str                                 # "a", "b", "c"
    src: str | None = None                  # its drawing (SVG url); None when no figure could be drawn
    built_from: str = ""                    # which of the artist's drawings it started from, e.g. "Girl"
    fit: bool = False                       # passed every check and has joints
    note: str | None = None                 # the first thing wrong with it when it is not fit, else the idea behind it
    score: float | None = None              # how much it looks like the same artist's work, 0-1


class CastLineup(BaseModel):
    """The candidates a character was chosen from (Cast step, a look that casts from its own drawings)."""
    picture: str | None = None              # all candidates side by side with gestures (PNG url)
    picked: str | None = None               # id of the candidate in use
    candidates: list[CastCandidate] = Field(default_factory=list)


class DesignCharacter(BaseModel):
    id: str
    name: str
    role: str
    library_id: str | None = None
    palette: list[str] = Field(default_factory=list)
    front: Drawing
    extras: list[Drawing] = Field(default_factory=list)  # three-quarter view, then poses
    lineup: CastLineup | None = None        # set when the character was built from the look's own drawings
    test_video: str | None = None           # its animation test (MP4 url), once made (reelgen/character_demo.py)
    drag_parts: list[str] = Field(default_factory=list)   # floppy parts its drawings have (hair, dupatta...), front first
    drag_checked: bool = False              # the "Mark floppy parts" button has run for it
    drag_note: str | None = None            # why a drawing could not take its floppy parts


class DesignSet(BaseModel):
    id: str
    name: str
    description: str
    angles: list[Drawing] = Field(default_factory=list)


class StoryDesign(BaseModel):
    characters: list[DesignCharacter]
    sets: list[DesignSet]
    props: list[Drawing] = Field(default_factory=list)
    planned: bool = False  # the kit step has made its plan (design_spec.json exists)
    alike: list[str] = Field(default_factory=list)  # pairs of characters whose silhouettes look alike (appeal check)


# ---------------------------------------------------------------- voices and sound (slice 5)


class VoiceRef(BaseModel):
    library_id: str
    voice_id: str
    name: str
    sample: str | None = None


class VoicePreview(BaseModel):
    generated_voice_id: str
    audio: str


class VoiceDesign(BaseModel):
    description: str
    previews: list[VoicePreview] = Field(default_factory=list)


class CharacterVoice(BaseModel):
    id: str
    name: str
    role: str
    lines: int
    voice: VoiceRef | None = None
    suggested_description: str
    design: VoiceDesign | None = None


class VoicedLine(BaseModel):
    speaker: str
    hinglish: str
    start: float
    end: float


class VoicedScene(BaseModel):
    id: str
    place: str
    start: float
    end: float
    note: str | None = None
    takes: int = 0
    lines: list[VoicedLine] = Field(default_factory=list)


class VoicedPart(BaseModel):
    part: int
    title: str
    audio: str | None = None
    duration: float | None = None
    scenes: list[VoicedScene] = Field(default_factory=list)
    checks: list["RetentionCheck"] = Field(default_factory=list)   # the reel study's voice numbers (advice)


class StoryVoices(BaseModel):
    narrator: VoiceRef
    characters: list[CharacterVoice]
    parts: list[VoicedPart]
    library: list[VoiceRef]


class SetVoiceRequest(BaseModel):
    library_id: str | None = None


class DesignVoiceRequest(BaseModel):
    description: str


class KeepVoiceRequest(BaseModel):
    generated_voice_id: str
    name: str | None = None


class SoundCandidate(BaseModel):
    freesound_id: int
    name: str
    username: str
    license: str
    duration: float
    preview: str


class SoundSlot(BaseModel):
    id: str
    role: Literal["music", "hit", "ambience", "sfx"]
    label: str
    scene: str | None = None
    line: int | None = None
    query: str
    candidates: list[SoundCandidate] = Field(default_factory=list)
    chosen: int | None = None


class HitLine(BaseModel):
    scene: str | None = None
    line: int | None = None
    type: str
    text: str
    at: Literal["line", "cut", "end"] = "line"   # a line's start, a picture cut, or the sting at the end (decision 0036)
    t: float | None = None                       # cut and end hits: when they play


class SoundTrack(BaseModel):
    """A track a reference reel uses from Instagram's music library: the creator adds it when posting, never our file."""
    title: str
    artist: str | None = None
    reel: str
    creator: str | None = None
    url: str | None = None
    views: int | None = None
    start_ms: int | None = None


class SoundReferenceReel(BaseModel):
    id: str
    creator: str | None = None
    views: int | None = None
    url: str | None = None
    seconds: float | None = None


class SoundReference(BaseModel):
    """Where the story's sound was learnt from (the look's reels, else the reel study's best of its format)."""
    source: Literal["look", "study"]
    label: str
    reels: list[SoundReferenceReel] = Field(default_factory=list)
    applied: list["LookApplied"] = Field(default_factory=list)
    tracks: list[SoundTrack] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class SoundMatchRow(BaseModel):
    """One measure of our mix next to the reference's."""
    id: str
    label: str
    reference: str
    ours: str
    ok: bool | None = None


class SoundPart(BaseModel):
    part: int
    title: str
    audio: str | None = None
    slots: list[SoundSlot] = Field(default_factory=list)
    hits: list[HitLine] = Field(default_factory=list)
    checks: list["RetentionCheck"] = Field(default_factory=list)   # the reel study's sound numbers (advice)
    match: list[SoundMatchRow] = Field(default_factory=list)      # our mix measured like the reference


class StorySound(BaseModel):
    planned: bool = False
    music: SoundSlot | None = None
    hits: list[SoundSlot] = Field(default_factory=list)
    parts: list[SoundPart] = Field(default_factory=list)
    mix_stale: bool = False
    reference: SoundReference | None = None


class ChooseSoundRequest(BaseModel):
    freesound_id: int | None = None


# ---------------------------------------------------------------- retention check (optional, after Voices)


class CheckLine(BaseModel):
    scene: str
    line: int


class RetentionCheck(BaseModel):
    id: str
    title: str
    status: Literal["pass", "warn", "fail"]
    detail: str
    why: str
    line: CheckLine | None = None


class RetentionFix(BaseModel):
    id: str
    check: str
    part: int
    scene: str
    line: int
    before: str
    hinglish: str
    devanagari: str
    why: str


class RetentionPart(BaseModel):
    part: int
    title: str
    duration: float | None = None
    checks: list[RetentionCheck] = Field(default_factory=list)
    fixes: list[RetentionFix] = Field(default_factory=list)


class StoryRetention(BaseModel):
    checked: bool = False
    checked_at: str | None = None
    estimated: bool = True
    rules_version: int = 0
    rules_updated: str = ""
    rules_source: str = ""
    parts: list[RetentionPart] = Field(default_factory=list)


# ---------------------------------------------------------------- storyboard (slice 6)


class FrameBox(BaseModel):
    left: float
    top: float
    width: float
    height: float


class StoryboardActor(FrameBox):
    id: str
    name: str
    src: str
    flip: bool = False
    pose: str = "standing"
    view: str = "front"
    speaking: bool = False
    subject: bool = False  # this actor is the shot's main subject (decision 0039)
    tilt: str | None = None  # CSS transform of the camera-height tilt; None at eye level or for a drawing from that height (decision 0041)
    tilt_origin: str | None = None  # "Xpx Ypx" inside the box


class StoryboardProp(FrameBox):
    id: str
    src: str
    flip: bool = False  # mirrored: the side the camera sees faces the other way than drawn (decision 0034)
    tilt: str | None = None  # as StoryboardActor.tilt (decision 0041)
    tilt_origin: str | None = None


class ShotCamera(BaseModel):
    type: str
    from_: float = Field(alias="from")
    to: float
    focus_x: float = 0.5
    focus_y: float = 0.5
    shake: float = 0.0  # handheld jitter layered on the move, 0-1 (decision 0035)
    orbit_to: str | None = None  # the other drawing of the place an orbit ends on (decision 0035)

    model_config = {"populate_by_name": True}


class LineCheck(BaseModel):
    verdict: str  # yes | partly | no: does the picture show what the line says
    shows: str = ""
    missing: str = ""
    fix: str = "none"  # none | plan | drawing


class LineCheckSummary(BaseModel):
    made_at: str = ""
    yes: int = 0
    partly: int = 0
    no: int = 0
    key_no: int = 0


class ShotLine(BaseModel):
    speaker: str
    hinglish: str
    check: LineCheck | None = None


class StoryboardShot(BaseModel):
    id: str
    start: float
    end: float
    scene: str
    setting: str
    setting_name: str = ""
    angle: str
    framing: str = ""
    transition_in: str = ""
    camera: ShotCamera
    set: str | None = None
    actors: list[StoryboardActor] = Field(default_factory=list)
    props: list[StoryboardProp] = Field(default_factory=list)
    held: list[str] = Field(default_factory=list)
    beat: str = ""
    lines: list[ShotLine] = Field(default_factory=list)
    subject: str | None = None  # the main subject's id: the quoted speaker, else the line's subject, else the shot's actor (decision 0039)
    camera_height: str = "eye"  # eye | low | high (decision 0041)


class StoryboardPart(BaseModel):
    part: int
    title: str
    duration: float | None = None
    audio: str | None = None
    estimated: bool = False   # planned on line times estimated from the script (no voice of this wording yet)
    shots: list[StoryboardShot] = Field(default_factory=list)
    rulebook_version: int | None = None   # the published rulebook the part was planned with (None: planned without)
    checks: list[RetentionCheck] = Field(default_factory=list)   # the reel study's face checks, as advice
    line_check: LineCheckSummary | None = None   # the per-line picture check of the made reel, when there is one


class StoryStoryboard(BaseModel):
    parts: list[StoryboardPart] = Field(default_factory=list)


# ---------------------------------------------------------------- animation (slice 7)


class AnimationShot(BaseModel):
    id: str
    start: float
    end: float
    framing: str = ""
    beat: str = ""


class AnimationPart(BaseModel):
    part: int
    title: str
    duration: float | None = None
    src: str | None = None
    audio: str | None = None
    shots: list[AnimationShot] = Field(default_factory=list)
    rounds: int = 0
    errors: int = 0
    warnings: int = 0
    checks: list[RetentionCheck] = Field(default_factory=list)   # the reel study's picture checks, measured (advice)


class StoryAnimation(BaseModel):
    parts: list[AnimationPart] = Field(default_factory=list)


class RenderInfo(BaseModel):
    status: Literal["rendering", "done", "failed"]
    url: str | None = None
    made_at: str | None = None
    seconds: float | None = None
    error: str | None = None
    cuts: dict[str, str] = Field(default_factory=dict)         # per-platform cuts: instagram / youtube -> url
    cut_errors: dict[str, str] = Field(default_factory=dict)


class MainVariant(BaseModel):
    index: int
    angle: str = ""
    hook_text: str = ""
    render: RenderInfo | None = None


class HookVariantView(BaseModel):
    index: int
    angle: str = ""
    hook_text: str = ""
    opening_text: str = ""
    why: str = ""
    status: Literal["not_made", "making", "made", "failed"]
    stale: bool = False       # made, but the main video (or this hook) changed since
    error: str | None = None
    made_at: str | None = None
    src: str | None = None    # the variant's composition, to play like the Animation step's
    audio: str | None = None
    render: RenderInfo | None = None


class VariantsPart(BaseModel):
    part: int
    main: MainVariant
    variants: list[HookVariantView] = Field(default_factory=list)
    caption: str = ""            # the copy-ready Instagram caption (script part, else the job's part.json)
    pinned_comment: str = ""


class StoryVariants(BaseModel):
    parts: list[VariantsPart] = Field(default_factory=list)


class RenderRequest(BaseModel):
    part: int
    variant: int | None = None


class SetLanguageRequest(BaseModel):
    language: StoryLanguage


class SetMechanicRequest(BaseModel):
    mechanic: StoryMechanic


class SetKindRequest(BaseModel):
    format: StoryFormat
    production: StoryProduction


class SetLengthRequest(BaseModel):
    length_s: int | None = Field(default=None, ge=15, le=180)   # None: Claude decides


class SuggestKindRequest(BaseModel):
    source: TranscriptSource | BriefSource = Field(discriminator="kind")


class KindSuggestion(BaseModel):
    format: StoryFormat
    length_s: Literal[30, 45, 60, 90] = 45
    why: str


# ------------------------------------------------------------------------------------------ Reel study (decision 0021)
# Responses are the engine's own JSON (examples/reel-study/game/web/api.md); only the request bodies are modelled here.
# The engine validates every field itself, so these only carry what was sent (routes use exclude_unset).

class StudyLinksRequest(BaseModel):
    links: str


class StudyJobDetailsRequest(BaseModel):
    creator: str | None = None
    views: int | str | None = None
    url: str | None = None
    format: str | None = None
    followers: int | str | None = None


# ------------------------------------------------------------------------------------------ Rules (decision 0022)

RuleSource = Literal["creator", "channel_data", "research", "reel_study", "template_reels", "advice"]
RuleStep = Literal["script", "hooks", "retention", "cast", "storyboard", "voices", "sound", "animation"]


class RulePlacement(BaseModel):
    section: str
    order: int | float = 0
    text: str


class RuleSetting(BaseModel):
    key: str
    value: bool | int | float | str
    step: RuleStep
    label: str = ""
    unit: str = ""


class Rule(BaseModel):
    id: str = Field(min_length=3, max_length=80, pattern=r"^[a-z]+\.[a-z0-9][a-z0-9\-]*$")
    title: str = Field(min_length=1, max_length=120)
    source: RuleSource
    evidence: str = ""
    kinds: dict[str, list[str]] = Field(default_factory=dict)
    status: Literal["active", "retired"] = "active"
    strength: Literal["must", "should", "idea"] = "must"
    placements: list[RulePlacement] = Field(default_factory=list)
    settings: list[RuleSetting] = Field(default_factory=list)
    check: dict[str, Any] | None = None
    history: list[dict[str, Any]] = Field(default_factory=list)


class RuleView(Rule):
    steps: list[RuleStep] = Field(default_factory=list)
    state: Literal["new", "edited", "retired", ""] = ""


class RuleSection(BaseModel):
    prompt: str
    step: RuleStep
    title: str


class RuleVersion(BaseModel):
    version: int
    published_at: str
    note: str = ""
    rules: int


class RulesView(BaseModel):
    draft_version: int
    published_version: int | None = None
    published_at: str = ""
    changed: list[str] = Field(default_factory=list)
    steps: list[RuleStep] = Field(default_factory=list)
    sections: dict[str, RuleSection] = Field(default_factory=dict)
    rules: list[RuleView] = Field(default_factory=list)
    versions: list[RuleVersion] = Field(default_factory=list)
    kind_values: dict[str, list[str]] = Field(default_factory=dict)   # the names a rule's kinds can use
    open_proposals: int = 0                                           # the reel study's proposals waiting


class PublishRulesRequest(BaseModel):
    note: str = Field(default="", max_length=500)


class RulePrompt(BaseModel):
    name: str
    text: str


class RulePrompts(BaseModel):
    step: RuleStep
    prompts: list[RulePrompt] = Field(default_factory=list)


class ApproveProposalRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    text: str | None = None
    kinds: dict[str, list[str]] | None = None


class StartRuleTrialRequest(BaseModel):
    story_id: str
    part: int = 1
    proposals: list[str] = Field(min_length=1)


VoicedPart.model_rebuild()
SoundPart.model_rebuild()


# ------------------------------------------------------------------------------------------------- channels

ChannelEnding = Literal["question", "follow", "reveal"]


class ChannelAccounts(BaseModel):
    instagram: str = ""
    youtube: str = ""


class Offer(BaseModel):
    id: str
    keyword: str
    gives: str


class GoalDefaults(BaseModel):
    asks: list[AskChoice] | Literal["writer"] = "writer"
    pace: StoryPace = "measured"


class ChannelDefaults(BaseModel):
    goal: StoryGoal = "story"
    look: str | None = None
    narrator: str | None = None      # a library voice id
    format: StoryFormat = "story"
    production: StoryProduction = "animation"
    parts: Literal[1, 3] = 1
    writer: Literal["room", "classic"] | None = None
    length_s: int | None = Field(default=None, ge=15, le=180)
    settings: dict[str, float] | None = None   # rule numbers a new story starts with; None from the form: keep them


class ChannelEndings(BaseModel):
    instagram: ChannelEnding = "follow"
    youtube: ChannelEnding = "follow"


class ChannelFinder(BaseModel):
    search_words: list[str] = Field(default_factory=list)
    seed_instagram: list[str] = Field(default_factory=list)
    seed_youtube: list[str] = Field(default_factory=list)
    weekly_cap: int = Field(default=10, ge=0, le=50)


class ChannelInput(BaseModel):
    name: str
    language: StoryLanguage = "hinglish"
    genre: str = "other"
    topics: list[str] = Field(default_factory=list)
    audience: str = ""
    accounts: ChannelAccounts = Field(default_factory=ChannelAccounts)
    offers: list[Offer] = Field(default_factory=list)
    goals: dict[str, GoalDefaults] = Field(default_factory=dict)
    defaults: ChannelDefaults = Field(default_factory=ChannelDefaults)
    endings: ChannelEndings = Field(default_factory=ChannelEndings)
    finder: ChannelFinder = Field(default_factory=ChannelFinder)


class ChannelCreate(ChannelInput):
    id: str


class Channel(ChannelCreate):
    stories: list[str] = Field(default_factory=list)   # ids of the stories that use this channel
    created_at: str = ""
    updated_at: str = ""


class ChannelOptions(BaseModel):
    genres: list[str]


class SetChannelRequest(BaseModel):
    channel: str | None = None


MakeNodeStatus = Literal["waiting", "running", "done", "kept", "failed", "blocked", "missing", "stopped"]


class MakeRequest(BaseModel):
    """Start the unattended run. `from_scratch` ignores what is done; `until` stops after that node (with what it
    waits for); `only` runs just these nodes (e.g. ["cast"] early, before the script)."""
    from_scratch: bool = False
    until: str | None = None
    only: list[str] | None = None


class MakeRunNode(BaseModel):
    name: str
    label: str
    step: str | None = None
    waits: list[str] = []
    status: MakeNodeStatus
    critical: bool = False
    calls: dict | None = None         # its model calls: n, failed, seconds, queue_s, to_request_s
    started_at: str | None = None
    ended_at: str | None = None
    t0: float | None = None           # seconds from the run's start
    t1: float | None = None
    seconds: float | None = None
    attempts: int = 0
    progress: str | None = None
    reason: str | None = None         # why it was kept, or why it is blocked
    error: str | None = None
    warnings: list[str] = []


class MakeRunQueued(BaseModel):
    task_id: str | None = None
    queued_at: str | None = None      # local time, no zone


class MakeRunPrep(BaseModel):
    status: Literal["running", "done", "failed", "stopped"]
    started_at: str | None = None
    finished_at: str | None = None
    seconds: float | None = None
    error: str | None = None
    nodes: list[MakeRunNode] = []


class MakeRun(BaseModel):
    story: str
    task_id: str | None = None
    status: Literal["running", "done", "failed", "stopped"]
    started_at: str | None = None
    finished_at: str | None = None
    seconds: float | None = None
    error: str | None = None
    failed: list[str] = []
    chain: list[str] = []             # the nodes that set the total, first to last
    warnings: list[str] = []
    nodes: list[MakeRunNode] = []
    # a quick story (starts from a ready world): `kind` "prep" while run.json is its preparation (started when the
    # script is approved), "make" once "Make it" runs; `queued` a "Make it" waiting for the preparation to finish;
    # `prep` the preparation a make run started from (its pieces and times, shown before the run's own)
    kind: Literal["make", "prep"] = "make"
    quick: bool = False
    queued: MakeRunQueued | None = None
    prep: MakeRunPrep | None = None

