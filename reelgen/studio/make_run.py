"""The unattended run: one command takes a story from an approved script to a rendered reel, nobody touching it.

The run is a graph of nodes (make_nodes holds what each one calls), run in ONE process on threads, so the
per-process limit on model calls holds for all of them. Every node starts as soon as the nodes it waits for are
done. While it runs the story's run lock is held and the steps it makes are `running`, so no step can be started
by hand. `work/<id>/run.json` records every node: state, times, a fingerprint of its inputs and outputs, errors and
warnings. Running again keeps what is done and still valid and makes the rest.

A node is still valid when: it finished before, the fingerprint of its inputs (the story files it reads, and the
output fingerprints of the nodes it waits for) is the same now, and the files it made are still there and, where
no later node rewrote them, unchanged. A node that fails is tried once more; if it fails again, everything that
does not need it still finishes, and the run ends failed with that node named.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from reelgen.studio import make_nodes, stories, tasks

RUN_FILE = "run.json"
CAST_FILE = "run_cast.json"      # the record of the cast drawn in the background, before the script exists
CAST_EARLY = "run_cast_early"    # config switch (default on): draw the cast in the background once the bible is approved
# A quick story (stories.is_quick: it starts from a ready world) is prepared once its script is approved: these nodes
# run in the background (run_prep), recorded in run.json with `kind: "prep"`; "Make it" then keeps them and makes the
# rest. A "Make it" pressed meanwhile waits for the preparation (QUEUED_FILE says so) for up to PREP_WAIT seconds.
PREP_NODES = ("cast", "hooks", "voices", "kit_plan", "sets", "props", "sound_prep")
QUEUED_FILE = "run_queued.json"
PREP_WAIT = "run_prep_wait_s"    # config: how long a queued "Make it" waits for the preparation (default 30 min)
PREP_WAIT_DEFAULT = 1800.0

STEP_OF: dict[str, str | None] = {
    "cast": "cast", "hooks": "hooks", "voices": "voices", "kit_plan": "kit", "sets": "kit", "props": "kit",
    "plan_drawings": "kit", "sound_prep": "sound", "storyboard": "storyboard", "prop_sides": "storyboard",
    "set_heights": "storyboard", "set_heights_late": "storyboard", "heights": "storyboard", "restage": "storyboard",
    "shots": "animate",
    "shots_redo": "animate", "sound_mix": "sound", "assemble": "animate", "line_check": "animate", "render": None,
}
# model calls on the chain that sets the total take a free slot first (llm.py reads `llm_priority`). The drawings a
# plan uses are on it: after the plan they hold up restaging and the page. The first shot calls are not, while some
# shots wait for those drawings (make_nodes.write_shots then asks in the background). The cast holds up the plan
# in a run; drawn in the background before the script exists it is background.
CRITICAL = {"cast", "hooks", "kit_plan", "storyboard", "plan_drawings", "prop_sides", "set_heights", "set_heights_late",
            "heights", "shots", "shots_redo", "assemble", "line_check"}
LABELS = {
    "cast": "Cast fronts", "hooks": "Hooks", "voices": "Voices", "kit_plan": "Kit plan", "sets": "Set angles",
    "props": "Props", "sound_prep": "Sound preparation", "storyboard": "Storyboard plan",
    "plan_drawings": "Poses and views the plan uses", "prop_sides": "Prop sides",
    "set_heights": "Sets from low and high", "set_heights_late": "New sets from low and high",
    "heights": "Drawn from low and high", "restage": "Restaging",
    "shots": "Shot animation", "shots_redo": "Waiting and stale shots written", "sound_mix": "Sound mix",
    "assemble": "Page, check and video", "line_check": "Each line's picture checked", "render": "Render and cuts",
}
FINISHED = ("done", "kept")
NOT_MADE = ("failed", "blocked", "missing")
VOICE_KEYS = {"voice_id", "voices", "voice_take", "voice_note"}      # what Voices writes into script.json
DRAWING_KEYS = {"svg", "rig", "poses", "views", "design_notes", "library_id", "library_drawings", "hose",
                "hose_report", "lineup", "drag", "heights", "angles"}
STORY_FIELDS = ("language", "kind", "channel", "length_s", "length_auto", "mechanic", "settings", "parts", "writer",
                "look", "from_templates", "template", "genre")
HARVEST = True       # refresh the library once at the end (tests switch it off)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# A step approved by hand is taken over only when the nodes it waits for are unchanged, except here: a storyboard the
# creator approved stays theirs while the voices (its timing) are unchanged; new drawings only need a restage, which
# the restage node after it does anyway. Re-planning it threw away a hand-made plan (Do Maa, 29 Nov).
ADOPT_WAITS = {"storyboard": ("voices",)}


def _base(name: str) -> str:
    return name.split(":")[0]


def _sha(data: Any) -> str:
    return hashlib.sha1(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


# --------------------------------------------------------------------------------------------------- fingerprints


def _strip(data: Any, keys: set[str]) -> Any:
    if isinstance(data, dict):
        return {k: _strip(v, keys) for k, v in data.items() if k not in keys}
    if isinstance(data, list):
        return [_strip(v, keys) for v in data]
    return data


def _bible_text(data: dict) -> dict:
    """The bible without what drawings add to it, so a drawing landing doesn't look like a new story."""
    return {k: _strip(v, DRAWING_KEYS) for k, v in data.items() if k not in ("props", "previews", "cast_check")}


def fingerprint(path: Path) -> str | None:
    """A file's fingerprint (None when missing). script.json leaves out what Voices writes into it, a design bible
    what drawings add; a folder is its files' names, sizes and times."""
    path = Path(path)
    if path.is_dir():
        items = sorted((str(p.relative_to(path)), p.stat().st_size, p.stat().st_mtime_ns)
                       for p in path.rglob("*") if p.is_file())
        return _sha(items)
    if not path.is_file():
        return None
    if path.suffix == ".json" and (path.name.startswith("script") or path.name == "bible.json"):
        data = stories.read_json(path)
        if isinstance(data, dict):
            return _sha(_bible_text(data) if path.name == "bible.json" else _strip(data, VOICE_KEYS))
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _rel(path: Path) -> str:
    return stories.rel_path(Path(path))


# ---------------------------------------------------------------------------------------------------------- graph


@dataclass
class Node:
    name: str
    waits: list[str]
    step: str | None
    critical: bool
    cid: str | None = None

    @property
    def label(self) -> str:
        return LABELS[_base(self.name)] + (f" · {self.cid}" if self.cid else "")


def build_graph(ctx: make_nodes.Ctx, raw: dict[str, Any]) -> dict[str, Node]:
    """The run's nodes for this story, each with what it waits for. Poses and turned views are drawn only once the
    storyboard says which it uses, one node per character (plan_drawings:<id>); the planned set angles and props from
    the kit plan on. Each extra waits only for what it is drawn from: a set seen from low or high starts at once when
    its eye-level angle is drawn (set_heights) and after the set angles when it is new (set_heights_late), a prop's sides for the props, a character from low or high for that character's views (heights:<id>)."""
    after_script = [] if raw.get("writer") == "room" else ["hooks"]   # a classic Hooks step rewrites script.json
    chars = list(dict.fromkeys(c["id"] for c in ctx.bible().get("characters") or [] if c.get("id")))
    per_char = [f"plan_drawings:{c}" for c in chars] or ["plan_drawings"]
    heights = [f"heights:{c}" for c in chars]
    drawings = ["sets", "props", *per_char, "prop_sides", "set_heights", "set_heights_late", *heights]
    waits: dict[str, list[str]] = {
        "cast": [],
        "hooks": [],
        "voices": list(after_script),
        "kit_plan": list(after_script),
        "sound_prep": list(after_script),             # the script only (cut hits are checked at the mix)
        "sets": ["kit_plan"],
        "props": ["kit_plan", "cast"],                 # a prop is drawn beside a drawn character
        "storyboard": ["kit_plan", "voices", "cast"],
        **{n: ["storyboard"] for n in per_char},
        "prop_sides": ["storyboard", "props"],
        "set_heights": ["storyboard"],                 # from eye-level angles that are drawn already
        "set_heights_late": ["set_heights", "sets"],   # from the angles the sets node was still drawing
        **{f"heights:{c}": ["storyboard", f"plan_drawings:{c}"] for c in chars},   # from that character's views
        "restage": ["storyboard", *drawings],
        "shots": ["storyboard", "props"],              # a shot's prompt lists its props' anchors
        "shots_redo": ["shots", "restage"],
        "sound_mix": ["storyboard", "voices", "sound_prep"],
        "assemble": ["shots_redo", "restage", *drawings, "sound_mix", "cast"],
        "line_check": ["assemble"],
        "render": ["line_check"],
    }
    graph = {n: Node(n, list(w), STEP_OF[_base(n)], _base(n) in CRITICAL, n.split(":", 1)[1] if ":" in n else None)
             for n, w in waits.items()}
    topo_order(graph)       # raises on a cycle
    return graph


def is_quick(cfg: dict | None) -> bool:
    """The story's config asks for the quick run (stories.quick_settings: a story that starts from a ready world)."""
    return bool((cfg or {}).get("run_quick"))


def quick_graph(raw: dict[str, Any]) -> dict[str, Node]:
    """The quick run's nodes: the preparation (cast, hooks, voices, kit plan, sets, props, sound preparation; made when
    the script is approved, run_prep) and the rest. The storyboard waits for the drawings and is planned only on what
    is drawn (no provisional sizes), so nothing is drawn after it: no plan_drawings, prop_sides, set_heights,
    set_heights_late or heights nodes. A low or high shot whose drawing is missing goes back to eye level, a figure
    with no drawing from that height is tilted (make_nodes.restage, as when such a drawing fails). Restaging applies
    that; the shots are written after it, all of them at once, so no shot is held and there is no shots_redo."""
    after_script = [] if raw.get("writer") == "room" else ["hooks"]
    waits: dict[str, list[str]] = {
        "cast": [],
        "hooks": [],
        "voices": list(after_script),
        "kit_plan": list(after_script),
        "sound_prep": list(after_script),
        "sets": ["kit_plan"],
        "props": ["kit_plan", "cast"],
        "storyboard": ["kit_plan", "voices", "cast", "sets", "props"],   # planned on what is drawn: wait for it
        "restage": ["storyboard"],
        "shots": ["restage"],
        "sound_mix": ["storyboard", "voices", "sound_prep"],
        "assemble": ["shots", "restage", "sound_mix", "cast"],
        "line_check": ["assemble"],
        "render": ["line_check"],
    }
    graph = {n: Node(n, list(w), STEP_OF[n], n in CRITICAL) for n, w in waits.items()}
    topo_order(graph)
    return graph


def story_graph(ctx: make_nodes.Ctx, raw: dict[str, Any]) -> dict[str, Node]:
    """The run's graph for this story: the quick one when its config asks for it, else build_graph's."""
    return quick_graph(raw) if is_quick(ctx.cfg) else build_graph(ctx, raw)


def topo_order(graph: dict[str, Node]) -> list[str]:
    order, seen, busy = [], set(), set()

    def visit(n: str) -> None:
        if n in seen:
            return
        if n in busy:
            raise ValueError(f"the run's graph has a cycle through {n}")
        busy.add(n)
        for d in graph[n].waits:
            if d in graph:
                visit(d)
        busy.discard(n)
        seen.add(n)
        order.append(n)
    for n in graph:
        visit(n)
    return order


def ancestors(graph: dict[str, Node], names: set[str]) -> set[str]:
    out, todo = set(), list(names)
    while todo:
        n = todo.pop()
        if n in out:
            continue
        out.add(n)
        todo += [d for d in graph[n].waits if d in graph]
    return out


def _expand(graph: dict[str, Node], names: list[str]) -> set[str]:
    out = set()
    for n in names:
        hit = [g for g in graph if g == n or (":" not in n and _base(g) == n)]   # a base name means each one
        if not hit:
            raise ValueError(f"There is no node {n!r} in the run; nodes: {', '.join(graph)}")
        out |= set(hit)
    return out


def selection(graph: dict[str, Node], until: str | None, only: list[str] | None) -> set[str]:
    """The nodes this run makes: all; or `until` and what it waits for; or exactly `only`."""
    if only:
        return _expand(graph, only)
    if until:
        return ancestors(graph, _expand(graph, [until]))
    return set(graph)


# ------------------------------------------------------------------------------------------------- story steps


def _needs_script(nodes: set[str]) -> bool:
    return any(_base(n) not in ("cast",) for n in nodes)


def prepare(story_id: str, nodes: set[str], graph: dict[str, Node], task_id: str | None = None) -> None:
    """Check the run may start and mark the steps it makes `running` (each remembers how it was, `before_run`),
    so the step-by-step path refuses while it runs. Steps already marked for this run are left as they are."""
    steps = sorted({graph[n].step for n in nodes if graph[n].step})

    def mark(raw: dict[str, Any]) -> None:
        if _needs_script(nodes) and raw["steps"]["script"]["status"] != "approved":
            raise stories.Conflict("Approve the Script first: the run starts from an approved script")
        if "cast" in nodes and raw["steps"]["bible"]["status"] != "approved":
            raise stories.Conflict("Approve the Story bible first: the cast is drawn from it")
        for name, st in raw["steps"].items():
            ours = st.get("before_run") is not None and st.get("task_id") in (None, task_id)
            if st["status"] == "running" and not (name in steps and ours):
                raise stories.Conflict(f"{stories.STEP_LABELS[name]} is still running")
        stamp = stories.now()
        if _needs_script(nodes) and raw["steps"].get("retention", {}).get("status") != "approved":
            raw["steps"]["retention"].update(status="approved", note="Skipped by the run", error=None,
                                             updated_at=stamp, approved_at=stamp, approved_by="run")
        for name in steps:
            st = raw["steps"][name]
            if st["status"] != "running":
                st["before_run"] = {k: st.get(k) for k in ("status", "note", "error", "approved_at", "approved_by")}
            # the step's own last task (a redo the creator ran) must not stay on it: it is finished, so loading the
            # story would reconcile this `running` step back to review before link_task gave it the run's task, and
            # the run would then see a hand-approved step as unapproved and make it again (Do Maa, 29 Nov)
            st.update(status="running", task_id=task_id, error=None,
                      note="Waiting in the unattended run", updated_at=stamp)
    stories.update_raw(story_id, mark)


def link_task(story_id: str, task_id: str) -> None:
    """Give the steps a prepared run marked the run's task, so a dead worker's steps are reconciled to failed."""
    def link(raw: dict[str, Any]) -> bool | None:
        hit = False
        for st in raw["steps"].values():
            if st["status"] == "running" and st.get("before_run") is not None and not st.get("task_id"):
                st["task_id"], hit = task_id, True
        return None if hit else False
    stories.update_raw(story_id, link)


def release(story_id: str, task_id: str | None = None) -> None:
    """Put back the steps a run marked but never settled (it could not start)."""
    def back(raw: dict[str, Any]) -> bool | None:
        hit = False
        for st in raw["steps"].values():
            if st["status"] == "running" and st.get("before_run") is not None and st.get("task_id") in (None, task_id):
                st.update(st.pop("before_run"), task_id=None, updated_at=stories.now())
                hit = True
        return None if hit else False
    stories.update_raw(story_id, back)


# -------------------------------------------------------------------------------------------------------- the run


@dataclass
class Run:
    story_id: str
    cfg: dict
    graph: dict[str, Node]
    selected: set[str]
    task_id: str | None = None
    from_scratch: bool = False
    on_event: Callable[[str, str, dict], None] | None = None
    nodes: dict[str, dict[str, Any]] = field(default_factory=dict)
    previous: dict[str, dict[str, Any]] = field(default_factory=dict)
    steps_before: dict[str, dict[str, Any]] = field(default_factory=dict)
    background: bool = False      # the cast drawn before the script exists: no step is marked, its own record
    kind: str = "make"            # "prep": a quick story's preparation (run.json `kind`)

    def __post_init__(self) -> None:
        self._lock = threading.RLock()
        self._t0 = time.monotonic()
        self.record: dict[str, Any] = {"story": self.story_id, "task_id": self.task_id, "status": "running",
                                       "started_at": _now(), "finished_at": None, "seconds": None, "error": None,
                                       "failed": [], "chain": [], "warnings": [],
                                       "selected": sorted(self.selected), "nodes": self.nodes}
        if is_quick(self.cfg) and not self.background:      # only a quick story's record says what it is
            self.record.update(kind=self.kind, quick=True)
        needed = ancestors(self.graph, self.selected)
        for name in topo_order(self.graph):
            if name not in needed:
                continue
            node = self.graph[name]
            self.nodes[name] = {"name": name, "label": node.label, "step": node.step, "waits": node.waits,
                                "status": "waiting", "critical": node.critical, "calls": None,
                                "runs": name in self.selected, "started_at": None, "ended_at": None, "t0": None,
                                "t1": None, "seconds": None, "attempts": 0, "progress": None, "reason": None,
                                "error": None, "warnings": [], "inputs": None, "outputs": {}, "output_key": None,
                                "made_ts": None}

    # ---- helpers
    def clock(self) -> float:
        return round(time.monotonic() - self._t0, 1)

    def path(self) -> Path:
        return stories.story_dir(self.story_id) / (CAST_FILE if self.background else RUN_FILE)

    def save(self) -> None:
        with self._lock:
            stories.write_json(self.path(), self.record)

    def ctx(self, name: str, step: Callable[[str], None] | None = None) -> make_nodes.Ctx:
        prio = "critical" if self.graph[name].critical else "background"
        return make_nodes.Ctx(self.story_id, {**self.cfg, "llm_priority": prio}, step or (lambda t: None),
                              cid=self.graph[name].cid)

    def emit(self, event: str, name: str) -> None:
        if self.on_event:
            try:
                self.on_event(event, name, dict(self.nodes[name]))
            except Exception:  # noqa: BLE001 - printing never stops the run
                pass

    # ---- fingerprints
    def _external(self, name: str) -> dict[str, Any]:
        """The story files a node reads that no node of the run makes."""
        ctx, base = self.ctx(name), _base(name)
        raw = ctx.raw()
        S = stories.story_dir(self.story_id)
        fields = {k: raw.get(k) for k in STORY_FIELDS}
        bible = lambda: fingerprint(ctx.bible_path())   # noqa: E731
        script = lambda: fingerprint(S / "script.json")   # noqa: E731
        hooks = lambda: fingerprint(S / "hooks.json")   # noqa: E731
        if base == "cast":
            return {"bible": bible(), "look": raw.get("look")}
        if base == "hooks":
            src = S / "script_before_hooks.json"
            out = {"script": fingerprint(src if src.is_file() else S / "script.json"), "fields": fields}
            return {**out, "hooks": hooks()} if raw.get("writer") == "room" else out
        if base == "voices":
            return {"script": script(), "hooks": hooks(), "voices": fingerprint(S / "voices.json"), "fields": fields}
        if base == "kit_plan":
            return {"script": script(), "bible": bible(), "look": raw.get("look")}
        if base == "sound_prep":
            return {"script": script(), "bible": bible(), "fields": fields}
        if base == "storyboard":
            return {"script": script(), "hooks": hooks(), "fields": fields}
        if base == "sound_mix":
            return {"fields": fields}
        return {}

    def input_key(self, name: str) -> str:
        deps = {d: self.nodes[d]["output_key"] for d in self.graph[name].waits if d in self.nodes}
        return _sha({"external": self._external(name), "deps": deps})

    def _outputs(self, name: str) -> dict[str, str | None]:
        return {_rel(p): fingerprint(p) for p in make_nodes.outputs(name, self.ctx(name))}

    def _finish_fingerprints(self, rec: dict[str, Any], name: str) -> None:
        rec["outputs"] = self._outputs(name)
        rec["output_key"] = _sha(rec["outputs"])
        rec["inputs"] = self.input_key(name)
        rec["made_ts"] = time.time()

    def _owner(self, path: str) -> str | None:
        """The node that made this file last (only it checks the file is unchanged; the others that it exists)."""
        best, at = None, -1.0
        for n, p in self.previous.items():
            if (p.get("outputs") or {}).get(path) is not None and float(p.get("made_ts") or 0) >= at:
                best, at = n, float(p.get("made_ts") or 0)
        return best

    def _intact(self, name: str, prev: dict[str, Any]) -> bool:
        for path, fp in (prev.get("outputs") or {}).items():
            if fp is None:
                continue
            now = fingerprint(stories.abs_path(path))
            if now is None or (self._owner(path) == name and now != fp):
                return False
        return True

    def _adoptable(self, name: str) -> bool:
        """Made by hand (its step approved by the creator since the last run made it, its files there): taken
        over as done. What the run made itself is judged only by its fingerprints."""
        waits = self.graph[name].waits
        only = ADOPT_WAITS.get(_base(name))
        if only is not None:
            waits = [d for d in waits if _base(d) in only]
        if any(self.nodes[d]["status"] != "kept" for d in waits if d in self.nodes):
            return False
        ctx = self.ctx(name)
        prev = self.previous.get(name)
        made = datetime.fromtimestamp(float(prev["made_ts"])).isoformat(timespec="seconds") \
            if prev and prev.get("made_ts") else ""
        if _base(name) == "render":
            if prev:
                return False
            parts = ctx.parts()
            for n in parts:
                folder = ctx.pdir(n)
                mp4, page = folder / f"{folder.name}.mp4", folder / "composition" / "index.html"
                if (stories.read_json(folder / "render.json") or {}).get("status") != "done" or not mp4.is_file() \
                        or not page.is_file() or mp4.stat().st_mtime < page.stat().st_mtime:
                    return False
            return bool(parts)
        step = self.graph[name].step
        st = self.steps_before.get(step) or {}
        if not step or st.get("status") != "approved" or st.get("approved_by") == "run":
            return False
        if prev and (st.get("approved_at") or "") <= made:
            return False
        return all(Path(p).exists() for p in make_nodes.outputs(name, ctx))

    def keep_reason(self, name: str) -> str | None:
        """Why this node needs no work now, or None."""
        if _base(name) == "cast" and make_nodes.cast_drawn(self.ctx(name)):
            return "The cast is drawn"
        if self.from_scratch:
            return None
        prev = self.previous.get(name)
        if prev and prev.get("status") in FINISHED and prev.get("inputs") == self.input_key(name) \
                and self._intact(name, prev):
            return f"Unchanged since {prev.get('ended_at') or 'the last run'}"
        if self._adoptable(name):
            return "Made and approved before the run"
        return None

    # ---- the steps in the studio
    def settle_step(self, step: str | None) -> None:
        if not step or self.background:
            return
        names = [n for n, r in self.nodes.items() if r["step"] == step and r["runs"]]
        states = [self.nodes[n]["status"] for n in names]
        if not names or any(s in ("waiting", "running") for s in states):
            return
        failed = [self.nodes[n] for n in names if self.nodes[n]["status"] == "failed"]
        not_made = [self.nodes[n] for n in names if self.nodes[n]["status"] in ("blocked", "missing")]
        # a step is made only when all of its nodes are: one this run doesn't reach (`until`) leaves it unmade
        not_made += [{"label": node.label, "reason": f"this run stops before {node.label}"}
                     for n, node in self.graph.items()
                     if node.step == step and n not in names
                     and (self.nodes.get(n) or {}).get("status") not in FINISHED]
        made = any(s == "done" for s in states)
        stamp = stories.now()
        clock = datetime.now().strftime("%H:%M")

        def fn(raw: dict[str, Any]) -> bool | None:
            st = raw["steps"][step]
            if st["status"] != "running" or st.get("task_id") not in (self.task_id, None):
                return False
            before = st.pop("before_run", None) or {}
            if failed:
                st.update(status="failed", error=f"{failed[0]['label']}: {failed[0]['error']}", note=None,
                          approved_at=None, approved_by=None)
            elif not_made:
                was = before.get("status") or "not_started"
                st.update(status="not_started" if was == "not_started" else "stale", error=None,
                          note=f"Not made by the run: {not_made[0]['reason']}", approved_at=None, approved_by=None)
            elif made:
                st.update(status="approved", error=None, note=f"Made by the run at {clock}", approved_at=stamp,
                          approved_by="run")
            elif before.get("status") == "approved":
                st.update(before)
            else:
                st.update(status="approved", error=None, note=f"Checked by the run at {clock}", approved_at=stamp,
                          approved_by="run")
            st["updated_at"] = stamp
            return None
        stories.update_raw(self.story_id, fn)

    # ---- model calls
    def call_stats(self, name: str, rec: dict[str, Any]) -> dict[str, Any] | None:
        """The model calls this node made, read from the call logs: those named for it (make_nodes.CALLS) that
        ended while it ran (a node of one character: those whose prompt names it). Count, seconds (the limiter's
        queue included), seconds queued in the limiter, seconds before the request went out."""
        names = make_nodes.CALLS.get(_base(name))
        if not names or rec.get("started_ts") is None:
            return None
        cid = self.graph[name].cid
        t0, t1 = rec["started_ts"] - 1, time.time() + 1
        out = {"n": 0, "failed": 0, "seconds": 0.0, "queue_s": 0.0, "to_request_s": 0.0}
        try:
            dirs = make_nodes.log_dirs(self.ctx(name))
        except Exception:  # noqa: BLE001
            return None
        for d in dirs:
            for f in d.glob("*.json") if d.is_dir() else []:
                call = f.name.split("_", 1)[-1][:-5]
                if not call.startswith(names):
                    continue
                try:
                    if not t0 <= f.stat().st_mtime <= t1:
                        continue
                    data = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if cid and f'"{cid}"' not in str(data.get("prompt") or ""):
                    continue
                out["n"] += 1
                out["failed"] += 1 if data.get("error") else 0
                out["seconds"] += float(data.get("seconds") or 0)
                out["queue_s"] += float(data.get("queue_s") or 0)
                out["to_request_s"] += float(((data.get("cc") or {}).get("time_to_request_ms") or 0)) / 1000
        return {k: round(v, 1) if isinstance(v, float) else v for k, v in out.items()} if out["n"] else None

    # ---- running nodes
    def _progress(self, name: str) -> Callable[[str], None]:
        def step(text: str) -> None:
            with self._lock:
                self.nodes[name]["progress"] = str(text)[:200]
                busy = [r["label"] for r in self.nodes.values() if r["status"] == "running"]
            if self.task_id:
                try:
                    tasks.update(self.task_id, step=" · ".join(busy)[:300] or str(text)[:300])
                except Exception:  # noqa: BLE001
                    pass
        return step

    def _execute(self, name: str) -> dict[str, Any]:
        """Run one node, trying once more when it fails (on this worker thread)."""
        if _base(name) == "cast" and not self.background and stories.cast_active(self.story_id):
            # the cast is being drawn in the background (the bible was approved): wait for it, draw only what it left
            self._progress(name)("Waiting for the cast drawn in the background")
            stories.wait_cast(self.story_id)
            if make_nodes.cast_drawn(self.ctx(name)):
                return {"warnings": []}
        last: Exception | None = None
        for attempt in (1, 2):
            with self._lock:
                self.nodes[name]["attempts"] = attempt
            try:
                return make_nodes.run(name, self.ctx(name, self._progress(name)))
            except Exception as exc:  # noqa: BLE001 - retried once, then reported
                last = exc
                with self._lock:
                    if attempt == 1:
                        self.nodes[name]["warnings"].append(f"Failed once, tried again: {_one_line(exc)}")
                self.save()
        raise last  # type: ignore[misc]

    def _start(self, name: str) -> None:
        with self._lock:
            rec = self.nodes[name]
            rec.update(status="running", started_at=_now(), t0=self.clock(), started_ts=time.time())
        self.save()
        self.emit("start", name)

    def _end(self, name: str, result: dict[str, Any] | None, error: Exception | None) -> None:
        with self._lock:
            rec = self.nodes[name]
            rec.update(ended_at=_now(), t1=self.clock())
            rec["seconds"] = round(rec["t1"] - rec["t0"], 1)
            if error is None:
                try:
                    self._finish_fingerprints(rec, name)
                except Exception as exc:  # noqa: BLE001 - outputs we can't read are a failure of the node
                    error = exc
            rec["calls"] = self.call_stats(name, rec)
            if error is None:
                rec["status"] = "done"
                rec["warnings"] += list((result or {}).get("warnings") or [])
                self.record["warnings"] += [f"{rec['label']}: {w}" for w in (result or {}).get("warnings") or []]
            else:
                rec.update(status="failed", error=_one_line(error))
        self.save()
        self.emit("end", name)
        self.settle_step(self.graph[name].step)

    def _keep(self, name: str, reason: str) -> None:
        with self._lock:
            rec = self.nodes[name]
            prev = self.previous.get(name) or {}
            if reason.startswith("Unchanged") and prev:
                rec.update(outputs=prev.get("outputs") or {}, output_key=prev.get("output_key"),
                           inputs=prev.get("inputs"), warnings=list(prev.get("warnings") or []),
                           made_ts=prev.get("made_ts"))
            else:
                self._finish_fingerprints(rec, name)
            rec.update(status="kept", reason=reason)
        self.save()
        self.emit("kept", name)
        self.settle_step(self.graph[name].step)

    def _block(self, name: str, status: str, reason: str) -> None:
        with self._lock:
            self.nodes[name].update(status=status, reason=reason)
        self.save()
        self.emit(status, name)
        self.settle_step(self.graph[name].step)

    def execute(self) -> dict[str, Any]:
        pending = [n for n in topo_order(self.graph) if n in self.nodes]
        running: dict[Any, str] = {}
        with ThreadPoolExecutor(max_workers=max(1, len(self.selected))) as pool:
            while pending or running:
                moved = True
                while moved:
                    moved = False
                    for name in list(pending):
                        deps = [d for d in self.graph[name].waits if d in self.nodes]
                        bad = [d for d in deps if self.nodes[d]["status"] in NOT_MADE]
                        if bad:
                            pending.remove(name)
                            self._block(name, "blocked", f"waits for {self.nodes[bad[0]]['label']}, which was not made")
                            moved = True
                            continue
                        if not all(self.nodes[d]["status"] in FINISHED for d in deps):
                            continue
                        pending.remove(name)
                        moved = True
                        try:
                            reason = self.keep_reason(name)
                        except Exception as exc:  # noqa: BLE001 - can't judge it: make it
                            reason = None
                            self.nodes[name]["warnings"].append(f"Couldn't check the last run: {_one_line(exc)}")
                        if reason:
                            self._keep(name, reason)
                        elif not self.nodes[name]["runs"]:
                            self._block(name, "missing", "not made yet, and this run doesn't make it")
                        else:
                            self._start(name)
                            running[pool.submit(self._execute, name)] = name
                if not running:
                    break
                done, _ = wait(list(running), return_when=FIRST_COMPLETED)
                for fut in done:
                    name = running.pop(fut)
                    try:
                        self._end(name, fut.result(), None)
                    except Exception as exc:  # noqa: BLE001
                        self._end(name, None, exc)
        return self.finish()

    def crashed(self, exc: BaseException) -> None:
        """The run itself stopped (not one node): what was running failed, the rest is not made."""
        why = f"The run stopped: {_one_line(exc)}"
        with self._lock:
            for rec in self.nodes.values():
                if rec["status"] == "running":
                    rec.update(status="failed", error=why, ended_at=_now(), t1=self.clock())
                elif rec["status"] == "waiting":
                    rec.update(status="blocked", reason="the run stopped")
            self.record.update(status="failed", error=why, finished_at=_now(), seconds=self.clock(),
                               failed=[n for n, r in self.nodes.items() if r["status"] == "failed"])
        self.save()
        for step in {r["step"] for r in self.nodes.values() if r["step"]}:
            try:
                self.settle_step(step)
            except Exception:  # noqa: BLE001 - release() below puts back whatever is left
                pass

    def finish(self) -> dict[str, Any]:
        with self._lock:
            failed = [n for n, r in self.nodes.items() if r["status"] == "failed"]
            missing = [n for n, r in self.nodes.items() if r["status"] in ("blocked", "missing") and r["runs"]]
            self.record.update(finished_at=_now(), seconds=self.clock(), failed=failed, chain=critical_chain(self.nodes))
            if failed:
                r = self.nodes[failed[0]]
                self.record.update(status="failed", error=f"{r['label']} failed: {r['error']}")
            elif missing:
                r = self.nodes[missing[0]]
                self.record.update(status="failed", error=f"{r['label']} was not made: {r['reason']}")
            else:
                self.record["status"] = "done"
        self.save()
        for step in {r["step"] for r in self.nodes.values() if r["step"]}:
            self.settle_step(step)
        return self.record


def _one_line(exc: BaseException) -> str:
    return " ".join(str(exc).split())[:600] or type(exc).__name__


def critical_chain(nodes: dict[str, dict[str, Any]]) -> list[str]:
    """The nodes that set the total: from the one that ended last, back through what each waited for longest."""
    ran = {n: r for n, r in nodes.items() if r.get("t1") is not None}
    if not ran:
        return []
    cur = max(ran, key=lambda n: ran[n]["t1"])
    chain = [cur]
    while True:
        deps = [d for d in ran[cur]["waits"] if d in ran]
        if not deps:
            break
        cur = max(deps, key=lambda d: ran[d]["t1"])
        chain.append(cur)
    return chain[::-1]


# ------------------------------------------------------------------------------------------------------- entries


def read_run(story_id: str) -> dict[str, Any] | None:
    data = stories.read_json(stories.story_dir(story_id) / RUN_FILE)
    return data if isinstance(data, dict) else None


def _plan(story_id: str, cfg: dict, until: str | None, only: list[str] | None
          ) -> tuple[dict[str, Any], dict, dict[str, Node], set[str]]:
    raw = stories.load_raw(story_id)
    scfg = stories.story_cfg(cfg, raw)
    graph = story_graph(make_nodes.Ctx(story_id, scfg), raw)
    return raw, scfg, graph, selection(graph, until, only)


def run(story_id: str, cfg: dict | None = None, *, task_id: str | None = None, from_scratch: bool = False,
        until: str | None = None, only: list[str] | None = None,
        on_event: Callable[[str, str, dict], None] | None = None, kind: str = "make") -> dict[str, Any]:
    """Make the story (or the chosen nodes) with nobody touching it; returns the run record (run.json). A quick
    story's make waits first for its preparation when that is still running (wait_for_prep)."""
    if cfg is None:
        from reelgen.config import load_config
        cfg = load_config()
    queued = False
    if kind == "make" and stories.is_quick(stories.load_raw(story_id)) and prep_pending(story_id):
        wait_for_prep(story_id, cfg, task_id)
        queued = True
    with stories.run_lock(story_id):
        try:
            raw, scfg, graph, selected = _plan(story_id, cfg, until, only)
            prepare(story_id, selected, graph, task_id)
        except Exception:
            release(story_id, task_id)
            if queued:
                _unqueue(story_id)
            raise
        before = {n: dict(st.get("before_run") or st) for n, st in stories.load_raw(story_id)["steps"].items()}
        last = read_run(story_id) or {}
        r = Run(story_id, scfg, graph, selected, task_id=task_id, from_scratch=from_scratch, on_event=on_event,
                previous={} if from_scratch else dict(last.get("nodes") or {}), steps_before=before, kind=kind)
        if kind == "make" and is_quick(scfg):
            _from_prep(r, last)
            r.save()                       # the make's record replaces the preparation's before the queue note goes
        if queued or (kind == "make" and is_quick(scfg)):
            _unqueue(story_id)
        try:
            record = r.execute()
        except BaseException as exc:
            r.crashed(exc)
            raise
        finally:
            release(story_id, task_id)     # nothing marked by this run stays `running`
    if HARVEST and kind == "make":
        try:
            from reelgen.studio import library
            library.harvest()
        except Exception as exc:  # noqa: BLE001 - the work is made; a library refresh can be retried
            print(f"library harvest after the run failed: {exc}", flush=True)
    return record


def start(story_id: str, from_scratch: bool = False, until: str | None = None, only: list[str] | None = None):
    """Start the run in a worker (the studio's "Make it"); returns the task. For a quick story whose preparation is
    still running the run is queued: its worker waits for the preparation, then makes the rest (run)."""
    from reelgen.config import load_config
    if stories.is_quick(stories.load_raw(story_id)) and prep_pending(story_id):
        return _start_queued(story_id, from_scratch, until, only)
    if stories.run_active(story_id):
        raise stories.Conflict(stories.RUN_BUSY)
    raw, _cfg, graph, selected = _plan(story_id, load_config(), until, only)
    prepare(story_id, selected, graph)
    title = stories._title(raw)
    try:
        task = tasks.create("story_make", f"Make it · {title}",
                            {"story": story_id, "from_scratch": from_scratch, "until": until, "only": only})
    except Exception:
        release(story_id)
        raise
    link_task(story_id, task.id)
    return task


def run_task(task: dict, cfg: dict, step: Callable[[str], None]) -> dict[str, Any]:
    """The worker's `story_make` action."""
    from reelgen.job import StageError
    p = task["params"]
    step("Starting the run")
    record = run(p["story"], cfg, task_id=task["id"], from_scratch=bool(p.get("from_scratch")),
                 until=p.get("until"), only=p.get("only"))
    if record["status"] != "done":
        raise StageError(record.get("error") or "The run failed")
    return {"kind": "make", "id": p["story"], "status": "done", "failed": []}


# ------------------------------------------------------------------------------------- the cast, before the script
# The cast is known once the bible is approved, long before the words are locked: its fronts are drawn then, in the
# background, by the run's own cast node alone. No step is marked (the creator goes on writing; the Cast step and a
# new bible refuse while it draws, stories.CAST_BUSY), it holds the story's cast lock (not the run lock), and a full
# run started meanwhile waits for it in its cast node instead of drawing the same characters again.


def cast_early_on(cfg: dict | None) -> bool:
    return bool((cfg or {}).get(CAST_EARLY, True))


def _cast_early_target(story_id: str, cfg: dict) -> str | None:
    """Why the cast isn't drawn early now, or None when it should be."""
    if not cast_early_on(cfg):
        return f"switched off ({CAST_EARLY})"
    raw = stories.load_raw(story_id)
    if raw["steps"]["bible"]["status"] != "approved":
        return "the bible isn't approved"
    if raw["steps"]["cast"]["status"] == "running":
        return "the Cast step is running"
    if stories.run_active(story_id) or stories.cast_active(story_id):
        return "a run is making the story"
    ctx = make_nodes.Ctx(story_id, cfg)
    if not ctx.bible().get("characters"):
        return "the bible has no cast"
    if make_nodes.cast_drawn(ctx):
        return "the cast is drawn"
    return None


def start_cast_early(story_id: str, cfg: dict | None = None):
    """Start drawing the story's missing fronts in a worker; the task, or None when there is nothing to do (or it is
    switched off). Never raises: the approval that calls it must not fail because of it."""
    try:
        if cfg is None:
            from reelgen.config import load_config
            cfg = load_config()
        if _cast_early_target(story_id, cfg):
            return None
        return tasks.create("story_cast_early", f"Cast drawn early · {stories._title(stories.load_raw(story_id))}",
                            {"story": story_id})
    except Exception as exc:  # noqa: BLE001 - the cast is drawn later by the step or the run instead
        print(f"drawing the cast early didn't start: {exc}", flush=True)
        return None


def run_cast_early(story_id: str, cfg: dict, task_id: str | None = None,
                   on_event: Callable[[str, str, dict], None] | None = None) -> dict[str, Any]:
    """Draw the missing fronts now (the run's cast node alone, background priority), holding the cast lock. Records
    run_cast.json and story.json `cast_early`; leaves every step as it is."""
    with stories.cast_lock(story_id):
        if stories.run_active(story_id):          # a run started first: its cast node draws them
            _note_early(story_id, {"task_id": task_id, "status": "skipped", "error": None, "finished_at": stories.now()})
            return {"story": story_id, "status": "done", "skipped": "a run is making the story", "nodes": {}}
        raw = stories.load_raw(story_id)
        scfg = stories.story_cfg(cfg, raw)
        graph = {"cast": Node("cast", [], None, False)}
        r = Run(story_id, scfg, graph, {"cast"}, task_id=task_id, on_event=on_event, background=True)
        stamp = stories.now()
        _note_early(story_id, {"task_id": task_id, "status": "running", "started_at": stamp})
        try:
            record = r.execute()
        except BaseException as exc:
            r.crashed(exc)
            _note_early(story_id, {"status": "failed", "error": _one_line(exc), "finished_at": stories.now()})
            raise
        _note_early(story_id, {"status": record["status"], "error": record.get("error"),
                               "finished_at": stories.now(), "seconds": record.get("seconds")})
    return record


def _note_early(story_id: str, fields: dict[str, Any]) -> None:
    def fn(raw: dict[str, Any]) -> None:
        raw["cast_early"] = {**(raw.get("cast_early") or {}), **fields}
    try:
        stories.update_raw(story_id, fn)
    except Exception:  # noqa: BLE001 - a note only
        pass


def run_cast_task(task: dict, cfg: dict, step: Callable[[str], None]) -> dict[str, Any]:
    """The worker's `story_cast_early` action."""
    from reelgen.job import StageError
    story = task["params"]["story"]
    step("Drawing the cast in the background")
    record = run_cast_early(story, cfg, task_id=task["id"])
    if record["status"] != "done":
        raise StageError(record.get("error") or "The cast couldn't be drawn")
    return {"kind": "make", "id": story, "status": "done", "failed": []}


# ------------------------------------------------------------------------------- a quick story's preparation
# A quick story starts from a ready world (stories.is_quick), so once its script is approved everything "Make it"
# needs before the storyboard can be made: the preparation (PREP_NODES), started by the approval in a worker. It is
# an ordinary run of those nodes only (`only`), holding the run lock (the steps it makes are `running` and settle as
# in any run) and the preparation lock (stories.prep_lock), recorded in run.json with `kind: "prep"` and in story.json
# `prep`. "Make it" pressed meanwhile is queued (QUEUED_FILE): its run waits for the preparation, then keeps what it
# made by the run's own resume (its fingerprints) and makes the rest; what the preparation could not make, the run
# makes, and says so in its warnings.

PREP_WAIT_MIN = 900.0       # a queued "Make it" never gives up before 15 minutes
PREP_POLL = 0.5


def _note_prep(story_id: str, fields: dict[str, Any]) -> None:
    def fn(raw: dict[str, Any]) -> None:
        raw["prep"] = {**(raw.get("prep") or {}), **fields}
    try:
        stories.update_raw(story_id, fn)
    except Exception:  # noqa: BLE001 - a note only
        pass


def _task_alive(task_id: str | None) -> bool:
    if not task_id:
        return False
    try:
        return tasks.get(task_id).status in ("queued", "running")
    except Exception:  # noqa: BLE001 - a task we can't read isn't waiting
        return False


def prep_pending(story_id: str) -> bool:
    """The story's preparation is running, or its worker was started and has not begun yet."""
    if stories.prep_active(story_id):
        return True
    note = stories.load_raw(story_id).get("prep") or {}
    return note.get("status") == "queued" and _task_alive(note.get("task_id"))


def _prep_target(story_id: str, cfg: dict | None = None) -> str | None:
    """Why the story isn't prepared now, or None when it should be."""
    raw = stories.load_raw(story_id)
    if not stories.is_quick(raw):
        return "it is not a quick story (it doesn't start from a ready world)"
    if raw["steps"]["script"]["status"] != "approved":
        return "the script isn't approved"
    if stories.run_active(story_id) or stories.prep_active(story_id):
        return "a run is making the story"
    return None


def start_prep(story_id: str, cfg: dict | None = None):
    """Start a quick story's preparation in a worker; the task, or None when there is nothing to do (not a quick
    story, ...). Never raises: the approval that calls it must not fail because of it."""
    try:
        if _prep_target(story_id, cfg):
            return None
        task = tasks.create("story_prepare", f"Getting ready · {stories._title(stories.load_raw(story_id))}",
                            {"story": story_id})
        _note_prep(story_id, {"task_id": task.id, "status": "queued", "queued_at": stories.now(), "started_at": None,
                              "finished_at": None, "error": None, "seconds": None})
        return task
    except Exception as exc:  # noqa: BLE001 - "Make it" makes everything instead
        print(f"preparing the story didn't start: {exc}", flush=True)
        return None


def run_prep(story_id: str, cfg: dict, task_id: str | None = None,
             on_event: Callable[[str, str, dict], None] | None = None) -> dict[str, Any]:
    """Make the preparation's nodes now (a run of PREP_NODES only, run.json `kind: "prep"`), holding the preparation
    lock. A run that holds the story already makes them itself: then nothing is done (`skipped`)."""
    with stories.prep_lock(story_id):
        if stories.run_active(story_id):
            _note_prep(story_id, {"task_id": task_id, "status": "skipped", "finished_at": stories.now()})
            return {"story": story_id, "status": "done", "skipped": "a run is making the story", "nodes": {}}
        _note_prep(story_id, {"task_id": task_id, "status": "running", "started_at": stories.now(), "error": None,
                              "finished_at": None, "seconds": None})
        try:
            record = run(story_id, cfg, task_id=task_id, only=list(PREP_NODES), on_event=on_event, kind="prep")
        except BaseException as exc:
            busy = isinstance(exc, stories.Conflict) and stories.run_active(story_id)
            _note_prep(story_id, {"status": "skipped" if busy else "failed", "error": None if busy else _one_line(exc),
                                  "finished_at": stories.now()})
            if busy:
                return {"story": story_id, "status": "done", "skipped": "a run is making the story", "nodes": {}}
            raise
        _note_prep(story_id, {"status": record["status"], "error": record.get("error"), "finished_at": stories.now(),
                              "seconds": record.get("seconds")})
    return record


def run_prep_task(task: dict, cfg: dict, step: Callable[[str], None]) -> dict[str, Any]:
    """The worker's `story_prepare` action."""
    from reelgen.job import StageError
    story = task["params"]["story"]
    step("Getting the story ready")
    record = run_prep(story, cfg, task_id=task["id"])
    if record["status"] != "done":
        raise StageError(record.get("error") or "The preparation failed")
    return {"kind": "make", "id": story, "status": "done", "failed": []}


def _queue(story_id: str, task_id: str | None) -> None:
    stories.write_json(stories.story_dir(story_id) / QUEUED_FILE, {"task_id": task_id, "queued_at": _now()})


def _unqueue(story_id: str) -> None:
    (stories.story_dir(story_id) / QUEUED_FILE).unlink(missing_ok=True)


def wait_for_prep(story_id: str, cfg: dict, task_id: str | None) -> None:
    """A quick story's "Make it" while its preparation runs: say so (QUEUED_FILE) and wait for it to end, for up to
    `run_prep_wait_s` seconds (never less than 15 minutes); Conflict when it is still running then."""
    _queue(story_id, task_id)
    limit = max(PREP_WAIT_MIN, float(cfg.get(PREP_WAIT) or PREP_WAIT_DEFAULT))
    if task_id:
        try:
            tasks.update(task_id, step="Getting ready: waiting for the preparation")
        except Exception:  # noqa: BLE001
            pass
    end = time.monotonic() + limit
    while prep_pending(story_id):
        if time.monotonic() >= end:
            _unqueue(story_id)
            raise stories.Conflict(f"The story was still being prepared after {limit / 60:.0f} minutes: press Make it "
                                   "again once it is ready")
        time.sleep(PREP_POLL)


def _start_queued(story_id: str, from_scratch: bool, until: str | None, only: list[str] | None):
    """"Make it" for a quick story whose preparation runs: a worker that waits for it (no step is marked yet: the
    preparation holds them)."""
    from reelgen.config import load_config
    raw = stories.load_raw(story_id)
    if raw["steps"]["script"]["status"] != "approved":
        raise stories.Conflict("Approve the Script first: the run starts from an approved script")
    _plan(story_id, load_config(), until, only)         # the nodes asked for exist
    task = tasks.create("story_make", f"Make it · {stories._title(raw)}",
                        {"story": story_id, "from_scratch": from_scratch, "until": until, "only": only, "queued": True})
    _queue(story_id, task.id)
    return task


def _from_prep(r: Run, last: dict[str, Any]) -> None:
    """A quick make started after its preparation: the preparation's pieces go in the record (`prep`, shown before
    the run's own), and when it did not finish the run says it makes what it left."""
    if last.get("kind") != "prep":
        return
    r.record["prep"] = {k: last.get(k) for k in ("status", "started_at", "finished_at", "seconds", "error")}
    r.record["prep"]["nodes"] = dict(last.get("nodes") or {})
    if last.get("status") != "done":
        why = last.get("error") or ("it stopped before the end" if last.get("status") == "running" else last.get("status"))
        r.record["warnings"].append(f"The preparation did not finish ({why}): this run makes what it left")


def read_queued(story_id: str, record: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """The "Make it" waiting for the preparation ({task_id, queued_at}), or None: only while run.json is the
    preparation's record and that run's task is still alive."""
    data = stories.read_json(stories.story_dir(story_id) / QUEUED_FILE)
    rec = record if record is not None else read_run(story_id)
    if not isinstance(data, dict) or (rec or {}).get("kind") != "prep" or not _task_alive(data.get("task_id")):
        return None
    return {"task_id": data.get("task_id"), "queued_at": data.get("queued_at")}


def run_view(story_id: str) -> dict[str, Any] | None:
    """run.json as the studio shows it: with `queued` while a quick story's "Make it" waits for its preparation."""
    rec = read_run(story_id)
    if rec is None:
        return None
    if rec.get("kind") == "prep":
        q = read_queued(story_id, rec)
        if q:
            rec = {**rec, "queued": q}
    return rec


# ------------------------------------------------------------------------------------------------------ timeline


def mmss(sec: float | None) -> str:
    if sec is None:
        return "-"
    sec = max(0.0, float(sec))
    return f"{int(sec // 60)}:{sec % 60:04.1f}"


def event_line(event: str, name: str, rec: dict[str, Any], clock: float) -> str:
    label = rec.get("label") or name
    if event == "start":
        return f"{mmss(clock):>7}  start  {label}"
    if event == "end":
        what = "done " if rec.get("status") == "done" else "FAIL "
        extra = f"  {rec.get('error')}" if rec.get("status") == "failed" else ""
        warn = f"  ({len(rec.get('warnings') or [])} warning(s))" if rec.get("warnings") else ""
        return f"{mmss(clock):>7}  {what} {label}  {rec.get('seconds')} s{warn}{extra}"
    return f"{mmss(clock):>7}  {event:<5}  {label}  {rec.get('reason') or ''}".rstrip()


def timeline(record: dict[str, Any]) -> str:
    """The run as a table (each node's start, end and seconds), the chain that set the total, and the total."""
    nodes = record.get("nodes") or {}
    rows = sorted(nodes.values(), key=lambda r: (r.get("t0") is None, r.get("t0") or 0, r["name"]))
    w = max([len(r.get("label") or r["name"]) for r in rows] + [4])
    out = [f"| {'Node':<{w}} | Start   | End     | Seconds | State   | Calls | Call s | Queued s | To request s |",
           f"|{'-' * (w + 2)}|---------|---------|---------|---------|-------|--------|----------|--------------|"]
    for r in rows:
        secs = "-" if r.get("seconds") is None else f"{r['seconds']:.1f}"
        c = r.get("calls") or {}
        n = f"{c['n']}" + (f" ({c['failed']} failed)" if c.get("failed") else "") if c else "-"
        cs, qs, ts = ((f"{c['seconds']:.0f}", f"{c['queue_s']:.0f}", f"{c['to_request_s']:.0f}") if c else ("-", "-", "-"))
        out.append(f"| {r.get('label') or r['name']:<{w}} | {mmss(r.get('t0')):>7} | {mmss(r.get('t1')):>7} "
                   f"| {secs:>7} | {r['status']:<7} | {n:>5} | {cs:>6} | {qs:>8} | {ts:>12} |")
    chain = record.get("chain") or []
    out.append("")
    out.append("Chain that set the total: " + (" -> ".join(nodes[n].get("label") or n for n in chain) or "-"))
    out.append(f"Total: {mmss(record.get('seconds'))}  ({record.get('status')})")
    if record.get("error"):
        out.append(f"Error: {record['error']}")
    for wtext in record.get("warnings") or []:
        out.append(f"Warning: {wtext}")
    return "\n".join(out)


def as_model(record: dict[str, Any]):
    """run.json as the API's MakeRun (nodes in the order they started)."""
    from reelgen.studio.schemas import MakeRun, MakeRunNode, MakeRunPrep, MakeRunQueued
    keys = MakeRunNode.model_fields

    def node_list(nodes: dict) -> list:
        rows = sorted((nodes or {}).values(), key=lambda r: (r.get("t0") is None, r.get("t0") or 0))
        return [MakeRunNode(**{k: r.get(k) for k in keys if r.get(k) is not None}) for r in rows]
    nested = ("nodes", "prep", "queued")
    extra: dict[str, Any] = {}
    if isinstance(record.get("prep"), dict):
        p = record["prep"]
        extra["prep"] = MakeRunPrep(**{k: p.get(k) for k in MakeRunPrep.model_fields
                                       if k != "nodes" and p.get(k) is not None}, nodes=node_list(p.get("nodes")))
    if isinstance(record.get("queued"), dict):
        extra["queued"] = MakeRunQueued(**record["queued"])
    return MakeRun(**{k: record.get(k) for k in MakeRun.model_fields if k not in nested and record.get(k) is not None},
                   nodes=node_list(record.get("nodes")), **extra)
