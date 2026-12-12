"""The night run (docs/night-runs.md): with nobody watching, Claude researches tonight's ideas for a channel, the
taste judge keeps the best that break none of the creator's veto rules, and each becomes a finished reel in its own
process: the writers' room's takes judged and one chosen, the words judged (and sent back to the room when they
break a rule), Make it, the finished picture judged (a shot that breaks a rule redrawn once). In the morning the
reels wait in the channel's Desktop folder, best first, each with a note; the creator posts one.

Files: `library/night/<cid>/<date>/night.json` (everything decided, and why), `<sid>.log` (each reel's process),
`llm/` (the idea and judge calls). Run: `python -m reelgen.night run --channel theredriverr`."""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen.config import ROOT, load_config
from reelgen.night import housekeeping, taste as T

STEP_TIMEOUT = 45 * 60          # one studio step (the room's script can take ~15 min)
POLL = 10


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def log(*a: Any) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ------------------------------------------------------------------------------------------------- night.json

@contextmanager
def _locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(".lock"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def read_night(path: Path) -> dict[str, Any]:
    with _locked(path):
        return json.loads(path.read_text(encoding="utf-8"))


def update_night(path: Path, fn: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    with _locked(path):
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        fn(data)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return data


def update_story(path: Path, sid: str, **fields: Any) -> None:
    def fn(d: dict[str, Any]) -> None:
        for s in d.get("stories") or []:
            if s["sid"] == sid:
                s.update(fields)
    update_night(path, fn)


# ------------------------------------------------------------------------------------------------- ideas

def _taste_note(taste: dict[str, Any]) -> str:
    rules = "\n".join(f"- Rule {r['n']}{' (VETO: an idea that breaks it is thrown away)' if r.get('veto') else ''}: "
                      f"{r['text']}" for r in taste.get("rules") or [])
    bonus = "\n".join(f"- Bonus: {b['text']}" for b in taste.get("bonus") or [])
    return ("These ideas are for tonight's night run: each idea you write may become a finished reel by morning with "
            "nobody checking it first, so every idea must stand on its own and keep to the creator's taste list "
            "below. A judge checks every idea against it; one that breaks a veto rule is thrown away. Write each "
            "brief so the writers' room can follow it without asking: the legend as people tell it, the fresh "
            "witness and world, the clue the hero reads, the twist and how the curse or threat is paid off.\n\n"
            f"{rules}\n{bonus}")


def propose(cid: str, s: dict[str, Any], cfg: dict[str, Any], llm: Any, posts: list[dict[str, Any]],
            n: int, avoid: list[str] = (), note: str = "") -> list[dict[str, Any]]:
    """`n` fresh ideas from the weekly planner's prompt (web search on), on the templates the taste list allows."""
    from reelgen import loop, weekly_plan
    taste = s["taste"]
    week = weekly_plan.week_start()
    g = weekly_plan.gather(cid, week)
    ch = g["channel"]
    variety = next((r for r in taste["rules"] if r["id"] == "variety"), None)
    banned = {h for r in taste["rules"] for h in r.get("template_hook_types") or []}
    allowed = [t for t in g.get("templates") or []
               if (T.template_info(t["id"]) or {}).get("hook_type") not in banned]
    keep = [t for t in allowed if not variety or
            T.code_verdict(variety, taste=taste, template=t["id"], posts=posts)["verdict"] != "fail"] or allowed
    g["recent"] = list(g.get("recent") or []) + list(avoid)
    if keep:
        tids = [t["id"] for t in keep]
        text = weekly_plan._templates_text(keep) + loop.remake_text(
            [r for r in g.get("remakes") or [] if r["id"] in tids])
    else:
        tids = None
        text = weekly_plan._week_text(g)
    text += weekly_plan.first_text(ch["genre"], cfg)
    variables = weekly_plan._variables(g, week, n, text)
    rids = [r["id"] for r in g.get("remakes") or []]
    data = llm.ask("plan_week", variables, schema=weekly_plan.schema(count=n, genre=ch["genre"]),
                   model=cfg["model_default"], effort="medium", max_tokens=16000, web=True, retries=2,
                   note=_taste_note(taste) + (f"\n\n{note}" if note else ""),
                   validate=lambda d: weekly_plan.validate_ideas(d, [], ch["language"], ch["genre"], count=n,
                                                                 template_ids=tids))
    return [weekly_plan._new_idea({**i, "day": i.get("day") or k}, k, rids) for k, i in enumerate(data["ideas"], 1)]


def idea_text(k: int, idea: dict[str, Any]) -> str:
    info = T.template_info(idea.get("template")) or {}
    return (f"Title: {idea['title']}\nTemplate: {info.get('name') or 'none'} (hook type {info.get('hook_type')})\n"
            f"Premise: {idea['premise']}\nOpening line: {idea.get('hook_line', '')}\nTwist: {idea.get('twist', '')}\n"
            f"Brief: {idea['brief']}")


def choose(ideas: list[dict[str, Any]], judged: list[dict[str, Any]], count: int, taste: dict[str, Any],
           posts: list[dict[str, Any]]) -> list[int]:
    """The best `count` ideas that break no veto rule and differ from each other in template and hook type."""
    variety = next((r for r in taste["rules"] if r["id"] == "variety"), None)
    order = sorted(range(len(ideas)), key=lambda k: (-judged[k]["score"], k))
    picked: list[int] = []
    taken: list[dict[str, Any]] = []
    for k in order:
        if judged[k]["vetoed"] or len(picked) >= count:
            continue
        tid = ideas[k].get("template")
        if variety and tid and taken and T.code_verdict(variety, taste=taste, template=tid, posts=posts,
                                                        taken=taken)["verdict"] == "fail":
            continue
        picked.append(k)
        taken.append({"template": tid, "hook_type": (T.template_info(tid) or {}).get("hook_type")})
    return picked


def create(cid: str, idea: dict[str, Any], s: dict[str, Any], date: str) -> str:
    """The idea as a studio story (nothing run), in the night's look."""
    from reelgen import channels
    from reelgen.studio import stories
    from reelgen.studio.schemas import BriefSource, CreateStoryRequest
    ch = channels.get_channel(cid)
    d = ch.get("defaults") or {}
    story = stories.create_story(CreateStoryRequest(
        title=idea["title"], look=s.get("look") or d["look"], parts=1, language=ch["language"],
        length_s=d.get("length_s"), format=idea["format"], production=d.get("production") or "animation",
        telling=idea["premise"][:4000], writer=d.get("writer") or "room", channel=cid, mechanic=idea["mechanic"],
        from_templates=True if idea.get("template") else None, template=idea.get("template") or None,
        source=BriefSource(kind="brief", brief=idea["brief"])))

    def mark(raw: dict[str, Any]) -> None:
        raw["night"] = {"date": date, "idea": idea["n"]}
        if isinstance(idea.get("pull"), dict):
            raw["idea_pull"] = idea["pull"]
    stories.update_raw(story.id, mark)
    return story.id


# ------------------------------------------------------------------------------------------------- one reel

class Dropped(Exception):
    """The taste list threw the reel out (a veto rule still broken after the rewrites)."""


def _status(sid: str, step: str) -> tuple[str, str | None]:
    from reelgen.studio import stories
    st = (stories.load_raw(sid)["steps"].get(step) or {})
    return st.get("status", "not_started"), st.get("error")


def run_and_wait(sid: str, step: str, note: str | None = None, tries: int = 2) -> None:
    """Run a studio step (with a note) and wait until it is ready for review; a failure is retried once."""
    from reelgen.studio import stories
    for attempt in range(tries):
        stories.run_step(sid, step, note)
        log("run", step, "(with a note)" if note else "")
        t0 = time.time()
        time.sleep(POLL)
        while True:
            status, error = _status(sid, step)
            if status in ("review", "approved"):
                log(step, "ready", f"{time.time() - t0:.0f} s")
                return
            if status == "failed":
                log(step, "FAILED", error)
                break
            if time.time() - t0 > STEP_TIMEOUT:
                raise RuntimeError(f"{step} took longer than {STEP_TIMEOUT // 60} min")
            time.sleep(POLL)
    raise RuntimeError(f"{step} failed twice: {error}")


def take_text(k: int, take: dict[str, Any]) -> str:
    info = T.template_info(take.get("template")) or {}
    return (f"Title: {take.get('title', '')}\nTemplate: {info.get('name') or 'none'} "
            f"(hook type {info.get('hook_type')})\nAngle: {take.get('angle', '')}\nTone: {take.get('tone', '')}\n"
            f"Story: {take.get('story', '')}\nPoint: {take.get('point', '')}")


def words_text(sid: str, cfg: dict[str, Any]) -> str:
    from reelgen import voice_pace
    from reelgen.room import common
    from reelgen.studio import stories
    words = common.read(sid, "words.json") or {}
    raw = stories.load_raw(sid)
    wps = voice_pace.wps(stories.narrator_voice_id(raw, cfg)) or 2.55
    t, lines = 0.0, []
    for line in words.get("lines") or []:
        n = len(str(line.get("text", "")).split())
        lines.append(f"[{t:4.1f}-{t + n / wps:4.1f} s] {line.get('speaker')}: {line.get('text')}")
        t += n / wps
    return (f"Title: {words.get('title') or raw.get('title')}\nAbout {t:.0f} s at the narrator's pace "
            f"({wps} words a second; the times are estimates).\n\n" + "\n".join(lines))


def _merge(*records: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for rec in records:
        for rid, v in (rec.get("verdicts") or {}).items():
            out[rid] = v.get("verdict", "unsure")
    return out


def one(cid: str, date: str, sid: str) -> None:
    """Take one night story from its idea to a judged, rendered reel; results go into night.json."""
    from reelgen import channels
    from reelgen.llm import LLM
    from reelgen.room import common
    from reelgen.studio import make_run, stories, story_room
    from reelgen.studio.schemas import TakeChoice
    path = T.night_dir(cid) / date / "night.json"
    s = T.load_settings(cid)
    taste = s["taste"]
    cfg = load_config()
    ch = channels.get_channel(cid)
    posts = T.recent_posts(cid, 5)
    night = read_night(path)
    taken = [{"template": x.get("template"), "hook_type": x.get("hook_type")}
             for x in night.get("stories") or [] if x["sid"] != sid]
    llm = LLM(cfg, T.night_dir(cid) / date / "llm")
    t0 = time.time()
    update_story(path, sid, status="running", started_at=_now())
    record: dict[str, Any] = {}
    try:
        # 1. the takes
        if _status(sid, "outline")[0] not in ("review", "approved"):
            run_and_wait(sid, "outline")
        rounds = []
        for rnd in range(2):
            data = common.read(sid, "takes.json") or {}
            takes = data.get("takes") or []
            judged = T.judge("take", takes, material=take_text, template_of=lambda t: t.get("template"), taste=taste,
                             channel=ch, posts=posts, llm=llm, cfg=cfg, taken=taken)
            rounds.append({"takes": [t.get("title") for t in takes], "recommended": data.get("recommended"),
                           "judged": judged})
            ok = [k for k, j in enumerate(judged) if not j["vetoed"]]
            if ok:
                break
            if rnd == 0:
                fixes = "\n".join(f"Take {k + 1}: " + "; ".join(T.fix_notes(j["verdicts"], T.rules_at(taste, "take")))
                                  for k, j in enumerate(judged))
                run_and_wait(sid, "outline", "The channel's taste list threw out all three takes:\n" + fixes +
                             "\nWrite three new takes that keep to every rule.")
        else:
            raise Dropped("all six takes broke a veto rule: " + "; ".join(
                f"\"{t}\" ({', '.join(j['vetoed'])})" for t, j in zip(rounds[-1]["takes"], rounds[-1]["judged"])))
        rec_k = data.get("recommended")
        best = max(ok, key=lambda k: (judged[k]["score"], k == rec_k))
        story_room.choose_take(sid, TakeChoice(chosen=best))
        stories.approve_step(sid, "outline")
        take = takes[best]
        tinfo = T.template_info(take.get("template")) or {}
        record.update(take=take.get("title"), take_n=best + 1, recommended=(rec_k + 1) if isinstance(rec_k, int) else None,
                      template=take.get("template"), template_name=tinfo.get("name"),
                      hook_type=tinfo.get("hook_type"), takes=rounds, take_judged=judged[best])
        update_story(path, sid, **record)
        log("took take", best + 1, "of", len(takes), "| room recommended", rec_k + 1 if isinstance(rec_k, int) else "-")

        # 2. the bible (the cast's fronts are drawn while the words are written)
        run_and_wait(sid, "bible")
        stories.approve_step(sid, "bible")
        make_run.start_cast_early(sid, cfg)

        # 3. the words
        run_and_wait(sid, "script")
        wrules = T.rules_at(taste, "words")
        words_rounds = []
        for rnd in range(3):
            wj = T.judge("words", [{}], material=lambda k, _: words_text(sid, cfg),
                         template_of=lambda _: take.get("template"), taste=taste, channel=ch, posts=posts, llm=llm,
                         cfg=stories.story_cfg(cfg, stories.load_raw(sid)), taken=taken)[0]
            words_rounds.append(wj)
            if not wj["failed"] or rnd == 2:
                break
            run_and_wait(sid, "script", "The channel's taste list found these problems in the words:\n" +
                         "\n".join(T.fix_notes(wj["verdicts"], wrules)) + "\nRewrite the words so they keep to it; "
                         "keep everything else that works.")
        if wj["vetoed"]:
            raise Dropped("the words still broke a veto rule after two rewrites: " + ", ".join(wj["vetoed"]))
        stories.approve_step(sid, "script")
        record.update(words_judged=wj, words_rounds=len(words_rounds))
        update_story(path, sid, **record)

        # 4. make it
        tm = time.time()
        rec = make_run.run(sid, cfg, on_event=lambda kind, node, info: log(kind, node, json.dumps(info)[:200]))
        if rec.get("status") != "done":
            raise RuntimeError(f"Make it ended {rec.get('status')}: {rec.get('error') or rec.get('failed')}")
        record["make_minutes"] = round((time.time() - tm) / 60, 1)

        # 5. the picture
        fj = frames(sid, take, taste, ch, cfg, llm)
        record.update(frames_judged={k: v for k, v in fj.items() if k != "first"}, flags=[
            f"{p['t']:.1f} s (shot {p['shot']}): {p['what']}" for p in fj.get("problems") or []],
            flag_frames=[p["frame"] for p in fj.get("problems") or [] if p.get("frame")])
        scores = [record["take_judged"]["score"], wj["score"], fj["score"]]
        record.update(status="made", score=sum(scores), verdicts=_merge(record["take_judged"], wj, fj),
                      bonus=bool(record["take_judged"].get("bonus") or wj.get("bonus")),
                      minutes=round((time.time() - t0) / 60, 1), finished_at=_now())
        update_story(path, sid, **record)
        log("made", sid, f"score {record['score']}", f"{record['minutes']} min")
    except Dropped as exc:
        update_story(path, sid, **record, status="dropped", why=str(exc), finished_at=_now(),
                     minutes=round((time.time() - t0) / 60, 1))
        log("DROPPED", exc)
    except Exception as exc:  # noqa: BLE001 - the other reel goes on; the morning note says what broke
        update_story(path, sid, **record, status="failed", error=f"{type(exc).__name__}: {exc}"[:800],
                     finished_at=_now(), minutes=round((time.time() - t0) / 60, 1))
        log("FAILED", traceback.format_exc())
        raise


def frames(sid: str, take: dict[str, Any], taste: dict[str, Any], ch: dict[str, Any], cfg: dict[str, Any],
           llm: Any) -> dict[str, Any]:
    """Judge the finished reel's stills; redraw the shots that break a rule once (at most 3), render, judge again."""
    from reelgen.studio import make_nodes, stories, story_animation, story_variants
    job = ROOT / "work" / f"{sid}-p1"
    video = job / f"{sid}-p1.mp4"
    plan = json.loads((job / "plan.json").read_text(encoding="utf-8"))
    title = plan.get("title") or stories.load_raw(sid).get("title") or sid
    kw = dict(title=title, title_picture=take.get("title") or title, taste=taste, channel=ch, llm=llm, cfg=cfg)
    first = T.judge_frames(video, plan, folder=job / "night_frames" / "r0", **kw)
    todo: dict[str, list[str]] = {}
    for p in first.get("problems") or []:
        todo.setdefault(p["shot"], []).append(p["fix"] or p["what"])
    if not todo:
        return first
    scfg = stories.story_cfg(load_config(), stories.load_raw(sid))
    fixed = []
    for shot, notes in list(todo.items())[:3]:
        try:
            story_animation._reanimate_shot(sid, 1, shot, scfg, " ".join(notes), log)
            fixed.append(shot)
        except Exception as exc:  # noqa: BLE001 - the shot stays as it was and is flagged
            log("couldn't redraw", shot, exc)
    if not fixed:
        return {**first, "first": None}
    with make_nodes.render_lock(log):
        story_variants.render_video(sid, 1, None, scfg, log)
    second = T.judge_frames(video, plan, folder=job / "night_frames" / "r1", **kw)
    return {**second, "redrawn": fixed, "first": {k: first[k] for k in ("verdicts", "problems", "score")}}


# ------------------------------------------------------------------------------------------------- delivery

def _safe(name: str) -> str:
    return "".join(c for c in name if c not in '/\\:*?"<>|').strip()[:80] or "reel"


def _script_part(sid: str) -> dict[str, Any]:
    try:
        return (json.loads((ROOT / "work" / sid / "script.json").read_text(encoding="utf-8")).get("parts") or [{}])[0]
    except (OSError, ValueError):
        return {}


def _verdict_lines(rec: dict[str, Any], taste: dict[str, Any]) -> list[str]:
    mark = {"pass": "yes", "fail": "NO", "unsure": "?"}
    out = []
    for r in taste.get("rules") or []:
        v = (rec.get("verdicts") or {}).get(r["id"])
        if v:
            out.append(f"  {mark.get(v, v):>3}  {r['n']:>2}. {r['text'].split('.')[0][:90]}")
    return out


def deliver(cid: str, date: str, label: str, s: dict[str, Any]) -> list[str]:
    """Copy the made reels to the Desktop folder, best first, each with a note; returns the folder's notes."""
    path = T.night_dir(cid) / date / "night.json"
    night = read_night(path)
    made = sorted([x for x in night.get("stories") or [] if x.get("status") == "made"],
                  key=lambda x: -float(x.get("score") or 0))
    folder = Path(os.path.expanduser(s.get("deliver_dir") or f"~/Desktop/Reels/{cid}")) / label
    folder.mkdir(parents=True, exist_ok=True)
    taste = s["taste"]
    for rank, x in enumerate(made, 1):
        sid = x["sid"]
        job = ROOT / "work" / f"{sid}-p1"
        part = _script_part(sid)
        title = part.get("title") or x.get("title") or sid
        base = f"{rank} - {_safe(title)}"
        files = []
        ig, yt, main = (job / f"{sid}-p1.instagram.mp4", job / f"{sid}-p1.youtube.mp4", job / f"{sid}-p1.mp4")
        src = ig if ig.is_file() else main
        dst = folder / f"{base}.mp4"
        shutil.copy2(src, dst)
        files.append(str(dst))
        if yt.is_file() and not (src.samefile(yt) or src.stat().st_size == yt.stat().st_size):
            shutil.copy2(yt, folder / f"{base} (YouTube).mp4")
            files.append(str(folder / f"{base} (YouTube).mp4"))
        for k, fr in enumerate(x.get("flag_frames") or [], 1):
            if Path(fr).is_file():
                d = folder / f"{base} - flag {k}.jpg"
                shutil.copy2(fr, d)
                files.append(str(d))
        dur = None
        try:
            dur = json.loads((job / "plan.json").read_text(encoding="utf-8")).get("duration")
        except (OSError, ValueError):
            pass
        rules_n = sum(1 for r in taste.get("rules") or [] if not r.get("veto"))
        lines = [
            f"{title}   (reel {rank} of {len(made)} tonight{'; the judge ranks it first' if rank == 1 else ''})",
            "", f"Post title (YouTube, the picture it names): {x.get('idea_title') or x.get('take') or title}",
            f"Short title (on the reel): {title}", "", "Caption:", str(part.get("caption") or "").strip() or "(none written)", "",
            f"Length: {dur:.1f} s, look {s.get('look')}" if dur else f"Look: {s.get('look')}",
            f"Written on the template: {x.get('template_name') or 'none'} (hook type {x.get('hook_type')})",
            f"The take: {x.get('take')} (take {x.get('take_n')} of 3; the room recommended {x.get('recommended')})",
            f"Why this idea: {x.get('why_idea') or ''}", "",
            f"Taste score: {x.get('score')} (ranking rules kept, across ideas, words and picture; {rules_n} rank, "
            f"+0.5 for a person's turn at the end{': yes' if x.get('bonus') else ': no'})",
            *_verdict_lines(x, taste)]
        if x.get("flags"):
            lines += ["", "Look at these before posting (the picture check still saw them after one redraw):",
                      *[f"  - {f}" for f in x["flags"]]]
        lines += ["", f"Made in {x.get('minutes')} min. Story in the studio: {sid}."]
        (folder / f"{base}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        files.append(str(folder / f"{base}.txt"))
        update_story(path, sid, status="delivered", rank=rank, files=files, title=title,
                     post_title=x.get("idea_title") or x.get("take") or title, delivered_at=_now())
    return [str(folder)]


def model_cost(cid: str, date: str, sids: list[str]) -> float:
    """What the night's model calls would cost at API list prices (the logs' `list_cost_usd`); on the Claude
    subscription backend this is usage of the plan, not a bill."""
    files = set((T.night_dir(cid) / date / "llm").glob("*.json"))
    for sid in sids:
        for folder in (ROOT / "work" / sid, ROOT / "work" / f"{sid}-p1", ROOT / "work" / f"{sid}-design"):
            files.update(f for f in folder.rglob("*.json") if "llm" in f.parts)
    total = 0.0
    for f in files:
        try:
            total += float(json.loads(f.read_text(encoding="utf-8")).get("list_cost_usd") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return round(total, 2)


def summary(cid: str, date: str, label: str, s: dict[str, Any]) -> Path:
    path = T.night_dir(cid) / date / "night.json"
    night = read_night(path)
    folder = Path(os.path.expanduser(s.get("deliver_dir") or f"~/Desktop/Reels/{cid}")) / label
    folder.mkdir(parents=True, exist_ok=True)
    out = [f"Night run for {cid}, {date} (started {night.get('started_at', '')[11:16]}, "
           f"finished {_now()[11:16]})", ""]
    done = sorted([x for x in night.get("stories") or [] if x.get("status") == "delivered"],
                  key=lambda x: x.get("rank") or 9)
    out.append(f"Reels ready: {len(done)}. Post the one you like; the scheduler reads which one from your YouTube "
               "Shorts (or from the story page when you mark it posted).")
    for x in done:
        out.append(f"  {x['rank']}. {x.get('title')}  (score {x.get('score')}, {x.get('minutes')} min"
                   f"{', ' + str(len(x.get('flags') or [])) + ' flag(s)' if x.get('flags') else ''})")
    for x in night.get("stories") or []:
        if x.get("status") in ("dropped", "failed"):
            out.append(f"  Not made: \"{x.get('title')}\": {x.get('why') or x.get('error')}")
    cost = model_cost(cid, date, [x["sid"] for x in night.get("stories") or []])
    update_night(path, lambda d: d.update(cost_usd_list=cost))
    out.append(f"Model use: about ${cost:.0f} at API list prices (it runs on the Claude subscription).")
    out += ["", "Ideas considered tonight:"]
    for i in night.get("ideas") or []:
        state = "made" if i.get("chosen") else ("thrown out: " + ", ".join(i.get("vetoed") or []) if i.get("vetoed")
                                                else "not chosen")
        out.append(f"  - {i['title']} (score {i.get('score')}; {state})")
    for note in night.get("notes") or []:
        out.append(f"Note: {note}")
    p = folder / "night.txt"
    p.write_text("\n".join(out) + "\n", encoding="utf-8")
    return p


# ------------------------------------------------------------------------------------------------- the night

@contextmanager
def _night_lock(cid: str):
    p = T.night_dir(cid) / "night.lock"
    p.parent.mkdir(parents=True, exist_ok=True)
    f = open(p, "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        raise SystemExit(f"A night run for {cid} is already running")
    try:
        yield
    finally:
        fcntl.flock(f, fcntl.LOCK_UN)
        f.close()


def run_night(cid: str, label: str | None = None, count: int | None = None, look: str | None = None,
              ideas_only: bool = False) -> Path:
    from reelgen import channels
    from reelgen.llm import LLM
    with _night_lock(cid):
        if not T.load_settings(cid).get("api_fallback"):
            # nobody is awake to approve paid API spend: when the subscription hits its limit the night stops
            # instead of moving on to ANTHROPIC_API_KEY (the reels' processes and studio workers inherit this)
            os.environ["REELGEN_LLM_MODE"] = "token_only"
        caffeinate = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
        try:
            return _run(cid, label, count, look, ideas_only, channels, LLM)
        finally:
            caffeinate.terminate()


def _run(cid, label, count, look, ideas_only, channels, LLM) -> Path:
    s = T.load_settings(cid)
    if look:
        s["look"] = look
    count = int(count or s.get("count") or 2)
    date = datetime.now().date().isoformat()
    label = label or date
    ndir = T.night_dir(cid) / date
    path = ndir / "night.json"
    if path.is_file() and any(x.get("status") in ("running", "made", "delivered")
                              for x in read_night(path).get("stories") or []):
        raise SystemExit(f"{path} already has tonight's reels; to make more, move it aside first")
    ndir.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    notes: list[str] = []
    for name, fn in (("picks", housekeeping.read_picks), ("clean-up", housekeeping.cleanup),
                     ("old Desktop reels", housekeeping.trash_old_desktop)):
        try:
            res = fn(cid)
            log(name, json.dumps(res, ensure_ascii=False, default=str)[:300])
        except Exception as exc:  # noqa: BLE001 - housekeeping never stops the night
            notes.append(f"{name} failed: {exc}")
    taste = s["taste"]
    ch = channels.get_channel(cid)
    posts = T.recent_posts(cid, 5)
    update_night(path, lambda d: d.update(channel=cid, date=date, label=label, look=s.get("look"), count=count,
                                          started_at=_now(), finished_at=None, stories=[], ideas=[], notes=notes,
                                          recent_posts=posts))
    llm = LLM(cfg, ndir / "llm")
    n = int(s.get("ideas") or 5)
    ideas = propose(cid, s, cfg, llm, posts, n)
    judged = T.judge("idea", ideas, material=idea_text, template_of=lambda i: i.get("template"), taste=taste,
                     channel=ch, posts=posts, llm=llm, cfg=cfg)
    picked = choose(ideas, judged, count, taste, posts)
    if len(picked) < count:
        log("only", len(picked), "ideas kept: asking once more")
        fixes = [f"\"{i['title']}\" was thrown out: " + "; ".join(T.fix_notes(j["verdicts"], T.rules_at(taste, "idea")))
                 for i, j in zip(ideas, judged) if j["vetoed"]]
        more = propose(cid, s, cfg, llm, posts, n, avoid=[i["title"] for i in ideas],
                       note="Earlier tonight:\n" + "\n".join(fixes))
        for k, i in enumerate(more, len(ideas) + 1):
            i["n"] = k
        mj = T.judge("idea", more, material=idea_text, template_of=lambda i: i.get("template"), taste=taste,
                     channel=ch, posts=posts, llm=llm, cfg=cfg)
        ideas, judged = ideas + more, judged + mj
        picked = choose(ideas, judged, count, taste, posts)
    for k, (i, j) in enumerate(zip(ideas, judged)):
        i.update(score=j["score"], vetoed=j["vetoed"], failed=j["failed"], verdicts=j["verdicts"],
                 summary=j["summary"], chosen=k in picked)
    update_night(path, lambda d: d.update(ideas=ideas))
    if len(picked) < count:
        notes.append(f"Only {len(picked)} idea(s) kept to the taste list tonight, so {len(picked)} reel(s).")
    if ideas_only:
        log("ideas only:", [ideas[k]["title"] for k in picked])
        return path
    sids = []
    for k in picked:
        sid = create(cid, ideas[k], s, date)
        info = T.template_info(ideas[k].get("template")) or {}
        sids.append(sid)
        update_night(path, lambda d, sid=sid, k=k, info=info: d["stories"].append({
            "sid": sid, "title": ideas[k]["title"], "idea_title": ideas[k]["title"], "idea": ideas[k]["n"],
            "why_idea": ideas[k].get("why"),
            "template": ideas[k].get("template"), "hook_type": info.get("hook_type"), "status": "queued"}))
        log("story", sid, "from idea", ideas[k]["n"], ideas[k]["title"])
    env = {**os.environ, "PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")}
    procs = []
    for sid in sids:
        out = open(ndir / f"{sid}.log", "a")
        procs.append(subprocess.Popen([sys.executable, "-m", "reelgen.night", "one", "--channel", cid, "--date", date,
                                       "--sid", sid], cwd=ROOT, env=env, stdout=out, stderr=subprocess.STDOUT))
        time.sleep(20)                    # the two stories' first calls don't land at once
    for p in procs:
        p.wait()
    update_night(path, lambda d: d.update(notes=notes))
    deliver(cid, date, label, s)
    update_night(path, lambda d: d.update(finished_at=_now()))
    note = summary(cid, date, label, s)
    log("night done:", note)
    return path
