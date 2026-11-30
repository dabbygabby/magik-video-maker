"""FastAPI server for ReelGen studio: the shared library over HTTP, plus the library's files."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from reelgen import styles
from reelgen.config import ROOT, load_config, load_env
from reelgen import channels as channels_mod
from reelgen import rulebook as rulebook_mod
from reelgen.job import StageError
from reelgen.studio import (
    freesound, library, plans_api, templates_api, waves_api, look_recreate, look_trace, looks, make_run, reel_study, rules, stories, story_animation, story_audio, story_design, story_hooks, story_kind, story_outline, story_retention, story_room, story_storyboard, story_variants, story_views, tasks, voices)
from reelgen.studio.scoreboard import router as scoreboard_router
from reelgen.studio.schemas import (
    Channel,
    ChannelCreate,
    ChannelInput,
    ChannelOptions,
    ReelChoicesRequest,
    SetChannelRequest,
    RatingRequest,
    StoryRoom,
    TakeChoice,
    OutlineChoice,
    AddSoundRequest,
    ApproveRecreationRequest,
    AddVoiceRequest,
    CreateStoryRequest,
    ChooseSoundRequest,
    DesignVoiceRequest,
    DrawCharacterRequest,
    FreesoundSearch,
    ItemPatch,
    KeepVoiceRequest,
    LibraryItem,
    LibraryKind,
    LibrarySummary,
    HookMain,
    HookVariantEdit,
    LineEdit,
    LookRecreation,
    LookSource,
    LookTrace,
    NewLookRequest,
    SetLookFramesRequest,
    RecreateLookRequest,
    RedoLookRequest,
    RunStepRequest,
    KindSuggestion,
    SetKindRequest,
    SetMechanicRequest,
    SetLanguageRequest,
    SetLengthRequest,
    SuggestKindRequest,
    SetVoiceRequest,
    SourceFile,
    StepName,
    Story,
    StoryBible,
    StoryDesign,
    StoryRetention,
    StoryOutline,
    StoryHooks,
    StoryScript,
    StorySound,
    StoryAnimation,
    StoryVariants,
    RenderRequest,
    MakeRequest,
    MakeRun,
    StoryStoryboard,
    StoryVoices,
    StorySummary,
    SwapCharacterRequest,
    UploadTranscriptRequest,
    RedrawCharacterRequest,
    Task,
    VoiceSampleRequest,
)

load_env()
app = FastAPI(title="ReelGen studio")
app.include_router(reel_study.router)
app.include_router(rules.router)
app.include_router(plans_api.router)
app.include_router(waves_api.router)
app.include_router(templates_api.router)
app.include_router(scoreboard_router)


@app.exception_handler(KeyError)
async def _not_found(_: Request, exc: KeyError) -> JSONResponse:
    return JSONResponse({"detail": f"not found: {exc.args[0] if exc.args else ''}"}, status_code=404)


@app.exception_handler(ValueError)
async def _bad_request(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(StageError)
async def _upstream(_: Request, exc: StageError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=502)


@app.exception_handler(stories.Conflict)
async def _conflict(_: Request, exc: stories.Conflict) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.get("/api/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/library")
def library_summary() -> LibrarySummary:
    return library.summary()


@app.post("/api/library/harvest")
def library_harvest() -> LibrarySummary:
    return library.harvest()


@app.get("/api/library/{kind}")
def library_list(kind: LibraryKind, include_retired: bool = False) -> list[LibraryItem]:
    return library.list_items(kind, include_retired=include_retired)


@app.get("/api/library/{kind}/{item_id}")
def library_item(kind: LibraryKind, item_id: str) -> LibraryItem:
    return library.get_item(kind, item_id)


@app.patch("/api/library/{kind}/{item_id}")
def library_patch(kind: LibraryKind, item_id: str, patch: ItemPatch) -> LibraryItem:
    return library.patch_item(kind, item_id, patch)


def _require_look(look: str) -> None:
    if look not in styles.names():
        raise HTTPException(422, f"unknown look {look!r}")


@app.post("/api/library/cast/draw")
def cast_draw(req: DrawCharacterRequest) -> Task:
    _require_look(req.look)
    return tasks.create("draw_character", f"Drawing {req.name}", req.model_dump())


@app.post("/api/library/cast/{item_id}/redraw")
def cast_redraw(item_id: str, req: RedrawCharacterRequest) -> Task:
    _require_look(req.look)
    item = library.get_item("cast", item_id)
    return tasks.create("redraw_character", f"Redrawing {item.name}", {**req.model_dump(), "item_id": item_id})


@app.post("/api/library/looks")
def looks_create(req: NewLookRequest) -> Task:
    return looks.create_look(req)


@app.get("/api/library/looks/{look_id}/source")
def looks_source(look_id: str) -> LookSource:
    return looks.source_view(look_id)


@app.post("/api/library/looks/{look_id}/frames")
def looks_frames(look_id: str, req: SetLookFramesRequest) -> Task:
    return looks.set_frames(look_id, req.picked)


@app.post("/api/library/looks/{look_id}/redo")
def looks_redo(look_id: str, req: RedoLookRequest) -> Task:
    return looks.redo_look(look_id, req.note)


@app.post("/api/library/looks/{look_id}/approve")
def looks_approve(look_id: str) -> LibraryItem:
    return looks.approve_look(look_id)


@app.get("/api/library/looks/{look_id}/recreation")
def looks_recreation(look_id: str) -> LookRecreation:
    return look_recreate.recreation_view(look_id)


@app.post("/api/library/looks/{look_id}/recreate")
def looks_recreate(look_id: str, req: RecreateLookRequest) -> Task:
    return look_recreate.start_recreation(look_id, req.note)


@app.post("/api/library/looks/{look_id}/recreation/approve")
def looks_recreation_approve(look_id: str, req: ApproveRecreationRequest) -> LookRecreation:
    return look_recreate.approve_recreation(look_id, req.round)


@app.get("/api/library/looks/{look_id}/trace")
def looks_trace(look_id: str) -> LookTrace:
    return look_trace.trace_view(look_id)


@app.post("/api/library/looks/{look_id}/trace")
def looks_trace_start(look_id: str, req: look_trace.TraceRequest | None = None) -> Task:
    return look_trace.start_trace(look_id, bool(req and req.fresh))


@app.post("/api/library/looks/{look_id}/trace/approve")
def looks_trace_approve(look_id: str) -> LookTrace:
    return look_trace.approve_trace(look_id)


@app.post("/api/library/looks/{look_id}/refs")
def looks_add_refs(look_id: str, req: look_trace.AddRefsRequest) -> Task:
    """Add reference screenshots to a look (draft or approved) and trace it again."""
    return look_trace.add_refs(look_id, req.images)


@app.post("/api/library/looks/{look_id}/trace/cast")
def looks_trace_cast(look_id: str, req: look_trace.CastRequest) -> LookTrace:
    """Switch on or off: stories in this look build their characters from the look's own traced drawings."""
    return look_trace.set_cast(look_id, req.enabled)


@app.delete("/api/library/looks/{look_id}")
def looks_delete(look_id: str) -> dict[str, bool]:
    looks.delete_look(look_id)
    return {"ok": True}


@app.get("/api/tasks")
def tasks_list() -> list[Task]:
    return tasks.list_tasks()


@app.get("/api/tasks/{task_id}")
def tasks_get(task_id: str) -> Task:
    return tasks.get(task_id)


@app.post("/api/library/voices")
def voices_add(req: AddVoiceRequest) -> LibraryItem:
    return voices.add_voice(req.voice_id, req.text)


@app.post("/api/library/voices/{item_id}/sample")
def voices_sample(item_id: str, req: VoiceSampleRequest) -> LibraryItem:
    return voices.voice_sample(item_id, req.text)


@app.get("/api/freesound/search")
def freesound_search(q: str, page: int = 1) -> FreesoundSearch:
    return freesound.search(q, page)


@app.post("/api/library/sounds")
def sounds_add(req: AddSoundRequest) -> LibraryItem:
    return freesound.add_sound(req.freesound_id, req.query, req.role)


@app.get("/api/sources")
def sources_list() -> list[SourceFile]:
    return story_views.list_sources()


@app.post("/api/sources")
def sources_upload(req: UploadTranscriptRequest) -> SourceFile:
    return story_views.upload_source(req)


@app.get("/api/stories")
def stories_list() -> list[StorySummary]:
    return stories.list_stories()


@app.post("/api/stories")
def stories_create(req: CreateStoryRequest) -> Story:
    return stories.create_story(req)


@app.post("/api/stories/suggest-kind")
def stories_suggest_kind(req: SuggestKindRequest) -> KindSuggestion:
    return story_kind.suggest_kind(req.source, load_config())


@app.get("/api/stories/{story_id}")
def stories_get(story_id: str) -> Story:
    return stories.get_story(story_id)


@app.put("/api/stories/{story_id}/language")
def stories_language(story_id: str, req: SetLanguageRequest) -> Story:
    return stories.set_language(story_id, req.language)


@app.put("/api/stories/{story_id}/length")
def stories_length(story_id: str, req: SetLengthRequest) -> Story:
    return stories.set_length(story_id, req.length_s)


@app.put("/api/stories/{story_id}/reel")
def stories_reel(story_id: str, req: ReelChoicesRequest) -> Story:
    return stories.set_reel_choices(story_id, req)


@app.put("/api/stories/{story_id}/channel")
def stories_channel(story_id: str, req: SetChannelRequest) -> Story:
    return stories.set_channel(story_id, req.channel)


def _channel_view(c: dict) -> Channel:
    return Channel(**c, stories=channels_mod.stories_using(c["id"]))


@app.get("/api/channels")
def channels_list() -> list[Channel]:
    return [_channel_view(c) for c in channels_mod.list_channels()]


@app.get("/api/channels/options")
def channels_options() -> ChannelOptions:
    return ChannelOptions(genres=list(rulebook_mod.genres()))


@app.get("/api/channels/{channel_id}")
def channels_get(channel_id: str) -> Channel:
    return _channel_view(channels_mod.get_channel(channel_id))


@app.post("/api/channels")
def channels_create(req: ChannelCreate) -> Channel:
    return _channel_view(channels_mod.create_channel(req.model_dump()))


@app.put("/api/channels/{channel_id}")
def channels_update(channel_id: str, req: ChannelInput) -> Channel:
    return _channel_view(channels_mod.update_channel(channel_id, req.model_dump()))


@app.delete("/api/channels/{channel_id}")
def channels_delete(channel_id: str) -> dict:
    channels_mod.delete_channel(channel_id)
    return {"ok": True}


@app.put("/api/stories/{story_id}/kind")
def stories_kind(story_id: str, req: SetKindRequest) -> Story:
    return stories.set_kind(story_id, req.format, req.production)


@app.put("/api/stories/{story_id}/mechanic")
def stories_mechanic(story_id: str, req: SetMechanicRequest) -> Story:
    return stories.set_mechanic(story_id, req.mechanic)


@app.post("/api/stories/{story_id}/steps/{step}/run")
def stories_run(story_id: str, step: StepName, req: RunStepRequest | None = None) -> Task:
    return stories.run_step(story_id, step, req.note if req else None,
                            req.item.model_dump() if req and req.item else None)


@app.post("/api/stories/{story_id}/steps/{step}/skip")
def stories_skip(story_id: str, step: StepName) -> Story:
    return stories.skip_step(story_id, step)


@app.post("/api/stories/{story_id}/steps/{step}/approve")
def stories_approve(story_id: str, step: StepName) -> Story:
    story = stories.approve_step(story_id, step)
    if step == "bible":       # the cast is known now: its fronts are drawn while the script is written
        make_run.start_cast_early(story_id)      # never raises; switched off by config run_cast_early: false
    if step == "script" and story.quick:   # a story from a ready world is prepared now: "Make it" has only the rest
        if make_run.start_prep(story_id):    # never raises
            story = stories.get_story(story_id)     # with its preparation queued
    return story


@app.get("/api/stories/{story_id}/bible")
def stories_bible(story_id: str) -> StoryBible:
    return story_views.get_bible(story_id)


@app.post("/api/stories/{story_id}/bible/characters/{character_id}/swap")
def stories_swap(story_id: str, character_id: str, req: SwapCharacterRequest) -> StoryBible:
    return story_views.swap_character(story_id, character_id, req.library_id)


@app.get("/api/stories/{story_id}/room")
def stories_room(story_id: str) -> StoryRoom:
    return story_room.room_view(story_id)


@app.put("/api/stories/{story_id}/room/take")
def stories_room_take(story_id: str, req: TakeChoice) -> StoryRoom:
    return story_room.choose_take(story_id, req)


@app.post("/api/stories/{story_id}/room/rating")
def stories_room_rating(story_id: str, req: RatingRequest) -> StoryRoom:
    return story_room.rate(story_id, req)


@app.get("/api/stories/{story_id}/outline")
def stories_outline(story_id: str) -> StoryOutline:
    return story_outline.get_outline(story_id)


@app.put("/api/stories/{story_id}/outline")
def stories_choose_outline(story_id: str, req: OutlineChoice) -> StoryOutline:
    return story_outline.choose(story_id, req)


@app.get("/api/stories/{story_id}/script")
def stories_script(story_id: str) -> StoryScript:
    return story_views.get_script(story_id)


@app.get("/api/stories/{story_id}/hooks")
def stories_hooks(story_id: str) -> StoryHooks:
    return story_hooks.hooks_view(story_id)


@app.put("/api/stories/{story_id}/hooks/{part}/main")
def stories_hooks_main(story_id: str, part: int, req: HookMain) -> StoryHooks:
    return story_hooks.set_main(story_id, part, req.index)


@app.put("/api/stories/{story_id}/hooks/{part}/variants/{index}")
def stories_hooks_variant(story_id: str, part: int, index: int, req: HookVariantEdit) -> StoryHooks:
    return story_hooks.edit_variant(story_id, part, index, req)


@app.get("/api/stories/{story_id}/design")
def stories_design(story_id: str) -> StoryDesign:
    return story_design.design_view(story_id)


@app.post("/api/stories/{story_id}/design/characters/{cid}/test")
def stories_character_test(story_id: str, cid: str) -> Task:
    return story_design.start_character_test(story_id, cid)


@app.patch("/api/stories/{story_id}/script/lines")
def stories_edit_line(story_id: str, edit: LineEdit) -> StoryScript:
    return story_views.edit_line(story_id, edit)


@app.get("/api/stories/{story_id}/animation")
def stories_animation(story_id: str) -> StoryAnimation:
    return story_animation.animation_view(story_id)


@app.get("/api/stories/{story_id}/variants")
def stories_variants(story_id: str) -> StoryVariants:
    return story_variants.variants_view(story_id)


@app.post("/api/stories/{story_id}/variants/{part}/{index}")
def stories_make_variant(story_id: str, part: int, index: int) -> Task:
    return story_variants.start_variant(story_id, part, index)


@app.post("/api/stories/{story_id}/render")
def stories_render(story_id: str, req: RenderRequest) -> Task:
    return story_variants.start_render(story_id, req.part, req.variant)


@app.post("/api/stories/{story_id}/make")
def stories_make(story_id: str, req: MakeRequest | None = None) -> Task:
    """Start the unattended run (approved script to rendered reel) in a worker."""
    req = req or MakeRequest()
    return make_run.start(story_id, from_scratch=req.from_scratch, until=req.until, only=req.only)


@app.get("/api/stories/{story_id}/run")
def stories_run_record(story_id: str) -> MakeRun:
    """The unattended run's record (run.json), for a progress view."""
    stories.load_raw(story_id)
    rec = make_run.run_view(story_id)
    if rec is None:
        raise HTTPException(404, "This story has no run yet")
    return make_run.as_model(rec)


@app.get("/api/stories/{story_id}/storyboard")
def stories_storyboard(story_id: str) -> StoryStoryboard:
    return story_storyboard.storyboard_view(story_id)


@app.get("/api/stories/{story_id}/retention")
def stories_retention(story_id: str) -> StoryRetention:
    return story_retention.retention_view(story_id)


@app.get("/api/stories/{story_id}/voices")
def stories_voices(story_id: str) -> StoryVoices:
    return story_audio.voices_view(story_id)


@app.put("/api/stories/{story_id}/voices/narrator")
def stories_set_narrator(story_id: str, req: SetVoiceRequest) -> StoryVoices:
    return story_audio.set_narrator(story_id, req.library_id)


@app.put("/api/stories/{story_id}/voices/characters/{cid}")
def stories_set_character_voice(story_id: str, cid: str, req: SetVoiceRequest) -> StoryVoices:
    return story_audio.set_character_voice(story_id, cid, req.library_id)


@app.post("/api/stories/{story_id}/voices/characters/{cid}/design")
def stories_design_voice(story_id: str, cid: str, req: DesignVoiceRequest) -> Task:
    return story_audio.start_design(story_id, cid, req.description)


@app.post("/api/stories/{story_id}/voices/characters/{cid}/keep")
def stories_keep_voice(story_id: str, cid: str, req: KeepVoiceRequest) -> StoryVoices:
    return story_audio.keep_voice(story_id, cid, req.generated_voice_id, req.name)


@app.get("/api/stories/{story_id}/sound")
def stories_sound(story_id: str) -> StorySound:
    return story_audio.sound_view(story_id)


@app.put("/api/stories/{story_id}/sound/slots/{slot_id}")
def stories_choose_sound(story_id: str, slot_id: str, req: ChooseSoundRequest) -> StorySound:
    return story_audio.choose_sound(story_id, slot_id, req.freesound_id)


(ROOT / "library").mkdir(exist_ok=True)
app.mount("/files/library", StaticFiles(directory=ROOT / "library"), name="library-files")
app.mount("/files/work", StaticFiles(directory=ROOT / "work"), name="work-files")


