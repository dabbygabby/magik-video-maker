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


StepName = Literal["source", "bible", "script", "hooks", "retention", "cast", "kit", "storyboard", "voices", "sound",
                   "animate"]
StepStatus = Literal["not_started", "running", "review", "approved", "failed", "stale"]


class StoryTaskResult(BaseModel):
    kind: Literal["story"]
    id: str
    step: StepName


class PlaybookTaskResult(BaseModel):
    kind: Literal["playbook"]
    id: str          # "marks", or the trial's id


class Task(BaseModel):
    id: str
    action: Literal["draw_character", "redraw_character", "story_bible", "story_script", "story_hooks", "story_polish",
                    "story_cast", "story_kit", "story_voices", "story_sound", "story_retention",
                    "story_storyboard", "story_animate", "design_voice", "make_look", "recreate_look", "trace_look",
                    "playbook_marks", "playbook_trial"]
    label: str
    status: TaskStatus
    step: str
    created_at: str
    finished_at: str | None = None
    error: str | None = None
    result: TaskResult | StoryTaskResult | PlaybookTaskResult | None = None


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


class StorySource(BaseModel):
    kind: Literal["transcript", "brief"]
    transcript: str | None = None
    brief: str | None = None
    excerpt: str = ""
    words: int = 0


StoryLanguage = Literal["hinglish", "english", "hindi"]


class StorySummary(BaseModel):
    id: str
    title: str
    look: str
    parts: int
    language: StoryLanguage = "hinglish"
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
    kind: Literal["character", "view", "pose", "prop", "angle"]
    id: str  # character id, prop id or angle name
    setting: str | None = None  # angle: the setting it belongs to
    pose: str | None = None  # pose: sitting | kneeling | lying
    pick: str | None = None  # character: use this candidate of its line-up instead of drawing again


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
    checks: list[str] = Field(default_factory=list)
    scenes: list[ScriptScene]


class StoryScript(BaseModel):
    title: str
    logline: str
    parts: list[ScriptPart]
    playbook_version: int | None = None        # the published playbook the script was written with
    hooks_playbook_version: int | None = None  # and the one the hooks and CTA were rewritten with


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
    scene: str
    line: int
    type: str
    text: str


class SoundPart(BaseModel):
    part: int
    title: str
    audio: str | None = None
    slots: list[SoundSlot] = Field(default_factory=list)
    hits: list[HitLine] = Field(default_factory=list)


class StorySound(BaseModel):
    planned: bool = False
    music: SoundSlot | None = None
    hits: list[SoundSlot] = Field(default_factory=list)
    parts: list[SoundPart] = Field(default_factory=list)
    mix_stale: bool = False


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


class StoryboardProp(FrameBox):
    id: str
    src: str


class ShotCamera(BaseModel):
    type: str
    from_: float = Field(alias="from")
    to: float
    focus_x: float = 0.5
    focus_y: float = 0.5

    model_config = {"populate_by_name": True}


class ShotLine(BaseModel):
    speaker: str
    hinglish: str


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


class StoryboardPart(BaseModel):
    part: int
    title: str
    duration: float | None = None
    audio: str | None = None
    estimated: bool = False   # planned on line times estimated from the script (no voice of this wording yet)
    shots: list[StoryboardShot] = Field(default_factory=list)
    playbook_version: int | None = None   # the published playbook the part was planned with (None: planned without)
    checks: list[RetentionCheck] = Field(default_factory=list)   # the playbook's picture numbers, as advice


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
    checks: list[RetentionCheck] = Field(default_factory=list)   # the playbook's picture numbers, measured (advice)


class StoryAnimation(BaseModel):
    parts: list[AnimationPart] = Field(default_factory=list)


# ------------------------------------------------------------------------------------------ Script improvements

PlaybookKind = Literal["proven", "pattern", "confirmed", "number", "technique", "hypothesis"]
PlaybookMark = Literal["fits", "covered", "not_applicable", "clashes"]


class NumberRow(BaseModel):
    median: float
    low: float
    high: float
    min: float
    max: float
    n: int


class PlaybookItem(BaseModel):
    id: str
    kind: PlaybookKind
    aspect: str = ""
    applies_to: str = "all"
    text: str
    target: str = ""
    evidence: str = ""
    unit: str | None = None
    all: NumberRow | None = None
    by_format: dict[str, NumberRow] = Field(default_factory=dict)
    by_language: dict[str, NumberRow] = Field(default_factory=dict)
    mark: PlaybookMark | None = None
    reason: str = ""
    marked_by: Literal["claude", "you"] | None = None
    on: bool = False
    on_by: Literal["claude", "you"] | None = None
    changed: bool = False


class PlaybookSource(BaseModel):
    exported_at: str | None = None
    playbook_version: int | None = None
    rulebook_version: int | None = None
    reels: int = 0
    formats: dict[str, int] = Field(default_factory=dict)
    languages: dict[str, int] = Field(default_factory=dict)
    number_languages: list[str] = Field(default_factory=list)


class PlaybookVersionSummary(BaseModel):
    version: int
    published_at: str
    note: str = ""
    items_on: int
    source: PlaybookSource


class PlaybookVersion(BaseModel):
    version: int
    published_at: str
    note: str = ""
    source: PlaybookSource
    items: list[PlaybookItem]


class PlaybookTrialSummary(BaseModel):
    id: str
    story: str
    title: str
    part: int
    language: str
    playbook_version: int | None
    created_at: str | None


class PlaybookCounts(BaseModel):
    fits: int = 0
    covered: int = 0
    not_applicable: int = 0
    clashes: int = 0
    unmarked: int = 0
    on: int = 0


class ScriptImprovements(BaseModel):
    source: PlaybookSource | None = None
    fetched_at: str | None = None
    marked_at: str | None = None
    items: list[PlaybookItem]
    counts: PlaybookCounts
    versions: list[PlaybookVersionSummary]
    current: int | None = None
    running: Task | None = None
    trials: list[PlaybookTrialSummary]


class TrialSide(BaseModel):
    part: dict
    duration: float
    checks: list[RetentionCheck]
    playbook_checks: list[RetentionCheck]


class PlaybookTrial(BaseModel):
    id: str
    story: str
    title: str
    part: int
    language: str
    playbook_version: int | None
    created_at: str | None
    with_playbook: TrialSide
    without_playbook: TrialSide


class SetPlaybookItemRequest(BaseModel):
    on: bool | None = None
    mark: PlaybookMark | None = None


class PublishPlaybookRequest(BaseModel):
    note: str = ""


class PlaybookTrialRequest(BaseModel):
    story_id: str
    part: int = 1


class SetLanguageRequest(BaseModel):
    language: StoryLanguage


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


class StudyScriptRequest(BaseModel):
    material: str | None = None
    language: str | None = None
    seconds: int | None = None
    format: str | None = None
    production: str | None = None
    audience: str | None = None
    notes: str | None = None


# ------------------------------------------------------------------------------------------ Rules (decision 0022)

RuleSource = Literal["creator", "channel_data", "research", "reel_study"]
RuleStep = Literal["script", "hooks", "retention", "storyboard", "voices", "sound", "animation"]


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


class PlaybookRule(BaseModel):
    id: str
    kind: str
    text: str
    target: str = ""
    steps: list[RuleStep] = Field(default_factory=list)


class PlaybookRules(BaseModel):
    version: int | None = None
    items: list[PlaybookRule] = Field(default_factory=list)


class RulesView(BaseModel):
    draft_version: int
    published_version: int | None = None
    published_at: str = ""
    changed: list[str] = Field(default_factory=list)
    steps: list[RuleStep] = Field(default_factory=list)
    sections: dict[str, RuleSection] = Field(default_factory=dict)
    rules: list[RuleView] = Field(default_factory=list)
    versions: list[RuleVersion] = Field(default_factory=list)
    playbook: PlaybookRules = Field(default_factory=PlaybookRules)


class PublishRulesRequest(BaseModel):
    note: str = Field(default="", max_length=500)


class RulePrompt(BaseModel):
    name: str
    text: str


class RulePrompts(BaseModel):
    step: RuleStep
    prompts: list[RulePrompt] = Field(default_factory=list)
