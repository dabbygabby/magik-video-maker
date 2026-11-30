"""The writers' room in the studio (decision 0024, docs/writers-room.md). A one-part story made in the studio is
written by the room (`raw["writer"] == "room"`): its Story step (the old Outline) researches, picks the model reel and
writes three takes for the creator to pick; the story bible is made from the chosen take; the Script step writes the
words, judges and rewrites them and directs them; Hooks only lets the creator pick among the writer's five openings;
Retention is not used (the judges read the script). The room's files are in work/<story>/room/."""
from __future__ import annotations

from typing import Any, Callable

from reelgen import asks as reel_asks
from reelgen.room import common, run as room_run, takes as room_takes
from reelgen.studio import stories, story_reuse
from reelgen.studio.schemas import (RatingRequest, RoomFact, RoomModelReel, RoomRating, RoomRound, RoomTake, RoomTemplateFit,
                                    RoomViewerRead, StoryRoom, TakeChoice)
from reelgen.transcript import load_transcript

Step = Callable[[str], None]
NOT_USED = stories.NOT_USED


def is_room(raw: dict[str, Any]) -> bool:
    return raw.get("writer") == "room"


def _template_ids(raw: dict[str, Any]) -> tuple[list[str], str | None]:
    """(candidate template ids, forced template) of a story written on templates ([], None otherwise)."""
    if not raw.get("from_templates"):
        return [], None
    forced = raw.get("template") or None
    if forced:
        return [], forced
    from reelgen import templates
    genre = stories.reel_kind(raw).get("genre")
    return [t["id"] for t in templates.for_story(raw.get("channel"), genre)], None


def _channel_audience(raw: dict[str, Any]) -> str | None:
    """The story's channel's audience (a studio story never carried it before), None without a channel."""
    if not raw.get("channel"):
        return None
    from reelgen import channels
    try:
        return channels.get_channel(raw["channel"]).get("audience") or None
    except (KeyError, OSError, ValueError):
        return None


def room_input(raw: dict[str, Any]) -> dict:
    """The room's input for a studio story: its source, the creator's telling, kind, audience and length."""
    ids, forced = _template_ids(raw)
    src = raw.get("source") or {}
    try:
        text = " ".join(s["text"] for s in load_transcript(stories.abs_path(src.get("transcript"))))
    except (TypeError, ValueError, OSError):
        text = src.get("brief") or ""
    return room_run.room_input(raw["id"], src.get("brief") or text, "brief" if src.get("kind") == "brief" else "transcript",
                               stories.reel_kind(raw), raw.get("telling") or "", raw.get("audience") or _channel_audience(raw),
                               None if raw.get("length_auto") and not raw.get("length_s") else raw.get("length_s"),
                               cast=story_reuse.cast_text(raw), mechanic=str(raw.get("mechanic") or "none"),
                               templates=ids, template=forced, wave=raw.get("wave"),
                               channel=raw.get("channel"), asks=reel_asks.of_story(raw))


def run_story(raw: dict[str, Any], cfg: dict, note: str | None, item: dict | None, step: Step) -> None:
    """The Story step: research, the model reel, three takes. A redo with a note only rewrites the takes."""
    inp = room_input(raw)
    story = raw["id"]
    research, model = common.read(story, "research.json"), common.read(story, "model.json")
    if note and research and model:
        step("Rewriting the three takes from your note")
        room_takes.run(story, cfg, inp, research, model, note=note, previous=common.read(story, "takes.json"))
        return
    room_run.plan_story(story, cfg, inp, step)


def chosen_take(story_id: str) -> dict:
    return common.chosen_take(common.read(story_id, "takes.json"))


def bible_source(story_id: str, source_text: str) -> str:
    """What the story bible is made from for a room story: the chosen take, then where it came from."""
    t = chosen_take(story_id)
    return (f"The story (the take the creator chose): {t.get('title', '')}\n{t.get('story', '')}\n\n"
            f"Where it came from:\n{source_text[:4000]}")


def run_script(raw: dict[str, Any], cfg: dict, note: str | None, item: dict | None, step: Step) -> None:
    """The Script step: words by one writer, punched up, judged, rewritten, directed (words locked)."""
    bible = stories.read_json(stories.abs_path(raw["bible"])) or {}
    if not bible.get("characters"):
        raise ValueError("Make the story bible first: the script is written for its cast")
    room_run.write_script(raw["id"], cfg, room_input(raw), bible, step, note=note)
    fresh = stories.load_raw(raw["id"])
    if fresh["steps"]["hooks"]["status"] in ("not_started", "stale"):   # the five openings come with the words
        stories.set_step(raw["id"], "hooks", "review")


def choose_take(story_id: str, req: TakeChoice) -> StoryRoom:
    """Pick (and maybe edit) a take; the bible and everything after it go out of date when they were made."""
    raw = stories.load_raw(story_id)
    data = common.read(story_id, "takes.json")
    if not data or not data.get("takes"):
        raise KeyError(f"{story_id} has no takes yet")
    if not 0 <= req.chosen < len(data["takes"]):
        raise ValueError(f"There is no take {req.chosen + 1}")
    edited = (req.edited or "").strip() or None
    changed = req.chosen != data.get("chosen") or edited != data.get("edited")
    room_takes.choose(story_id, req.chosen, edited)
    if changed:
        def stale(fresh: dict[str, Any]) -> bool | None:
            steps = stories.order(fresh)
            later = steps[steps.index("outline") + 1:]
            if not any(fresh["steps"][s]["status"] != "not_started" for s in later):
                return False
            stories.mark_stale(fresh, later)
            return None
        stories.update_raw(story_id, stale)
    return room_view(story_id)


def rate(story_id: str, req: RatingRequest) -> StoryRoom:
    """The creator's keep / meh / bad on the script: room/ratings.json, the test set every change is measured on."""
    stories.load_raw(story_id)
    words = common.read(story_id, "words.json") or {}
    summary = common.read(story_id, "room.json") or {}
    ratings = common.read(story_id, "ratings.json") or []
    ratings.append({"at": stories.now(), "rating": req.rating, "why": req.why.strip(), "round": summary.get("best"),
                    "title": words.get("title", "")})
    common.write(story_id, "ratings.json", ratings)
    return room_view(story_id)


def _fit_list(fit: Any) -> list[dict]:
    if isinstance(fit, dict):
        return [{"id": k, "why": str(v)} for k, v in fit.items()]
    return [f for f in fit or [] if isinstance(f, dict) and f.get("id")]


def room_view(story_id: str) -> StoryRoom:
    stories.load_raw(story_id)
    r = common.read(story_id, "research.json") or {}
    m = common.read(story_id, "model.json")
    tk = common.read(story_id, "takes.json") or {}
    summary = common.read(story_id, "room.json") or {}
    best = summary.get("best")
    judged = common.read(story_id, f"judged_r{best}.json") if isinstance(best, int) else None
    tmpl_names: dict[str, str] = {}
    for tid in {t.get("template") for t in tk.get("takes") or [] if t.get("template")}:
        try:
            from reelgen import templates
            tmpl_names[tid] = templates.load(tid).get("name", "")
        except Exception:
            tmpl_names[tid] = ""
    takes_out = []
    for t in tk.get("takes") or []:
        d = {k: t.get(k) for k in RoomTake.model_fields if t.get(k) is not None}
        if t.get("template"):
            d["template_name"] = tmpl_names.get(t["template"]) or None
        takes_out.append(RoomTake(**d))
    is_tmpl = bool(m) and m.get("mode") == "template"
    return StoryRoom(
        facts=[RoomFact(fact=f.get("fact", ""), source=f.get("source", ""), use=f.get("use", "")) for f in r.get("facts") or []],
        situations=[s.get("situation", "") for s in r.get("situations") or []],
        terms=[f"{x.get('term', '')}: {x.get('meaning', '')}" for x in r.get("terms") or []],
        risks=[x.get("risk", "") for x in r.get("risks") or []],
        model=(RoomModelReel(mode="template", templates=list(m.get("templates") or []), why=m.get("why", ""),
                             fit=[RoomTemplateFit(**f) for f in _fit_list(m.get("fit"))]) if is_tmpl else
               RoomModelReel(reel=m["reel"], why=m.get("why", ""), format=m.get("format", ""), language=m.get("language", ""),
                             views=int(m.get("views") or 0), duration=float(m.get("duration") or 0),
                             structure=m.get("structure", "")) if m else None),
        takes=takes_out,
        recommended=int(tk.get("recommended") or 0), why=tk.get("why", ""), chosen=tk.get("chosen"), edited=tk.get("edited"),
        rounds=[RoomRound(**x) for x in summary.get("rounds") or []], best=best,
        viewers=[RoomViewerRead(score=int(v.get("score") or 0), swiped_at=v.get("swiped_at"), remember=v.get("remember", ""),
                                send_to=(v.get("send") or {}).get("to", "") if (v.get("send") or {}).get("yes") else "",
                                biggest_fix=v.get("biggest_fix", ""), confusing=list(v.get("confusing") or []))
                 for v in (judged or {}).get("viewer") or []],
        vs_winner=((judged or {}).get("winner") or {}).get("verdict", ""),
        hold_up=((judged or {}).get("winner") or {}).get("hold_up", ""),
        fixes=list(((judged or {}).get("winner") or {}).get("fixes") or []),
        ratings=[RoomRating(**x) for x in common.read(story_id, "ratings.json") or []])
