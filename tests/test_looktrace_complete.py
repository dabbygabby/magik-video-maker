"""Looks v3 complete.py: who is in front of whom, which pixels were hidden, and the completed model (Claude faked).

Every scene is drawn by hand as numpy arrays at the size of a subject crop (scale 2), so the screenshot and every crop are the
same picture unless a test says otherwise. Shapes are checked in the middle of areas with a few px of slack at the edges.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from reelgen.looktrace import complete as cp, svgpath as sp, tidy

ROOT = Path(__file__).resolve().parent.parent
WHITE, BLUE, BROWN, BLACK, PURPLE = (255, 255, 255), (40, 70, 200), (70, 35, 20), (0, 0, 0), (110, 40, 140)
H, W = 400, 300                                             # crop px (scale 2): the screenshot is 150 x 200


# ---- helpers -------------------------------------------------------------------------------------------------------
def canvas(colour=WHITE, h=H, w=W):
    return np.full((h, w, 3), colour, dtype=np.uint8)


def rect(arr, x0, y0, x1, y1, value):
    arr[y0:y1, x0:x1] = value


def disc(h, w, cx, cy, r):
    ys, xs = np.mgrid[0:h, 0:w]
    return (xs - cx) ** 2 + (ys - cy) ** 2 <= r * r


def box_of(mask, scale=2):
    ys, xs = np.nonzero(mask)
    return [int(xs.min() // scale), int(ys.min() // scale), int(xs.max() // scale) + 1, int(ys.max() // scale) + 1]


def grow(mask, r):
    """Square dilation by r px (numpy only)."""
    out = mask.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            sh = np.zeros_like(mask)
            ys, yd = (slice(dy, None), slice(0, mask.shape[0] - dy)) if dy >= 0 else (slice(0, dy), slice(-dy, None))
            xs, xd = (slice(dx, None), slice(0, mask.shape[1] - dx)) if dx >= 0 else (slice(0, dx), slice(-dx, None))
            sh[ys, xs] = mask[yd, xd]
            out |= sh
    return out


def shrink(mask, r):
    return ~grow(~mask, r)


def folder(tmp_path, sid, rgb, labels, parts, origin=(0, 0), scale=2, other=None):
    """A subject folder as segment.label_parts writes it."""
    d = Path(tmp_path) / sid
    d.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb).save(d / "crop.png")
    Image.fromarray(labels.astype(np.uint8)).save(d / "labels.png")
    Image.fromarray(np.where(labels > 0, 255, 0).astype(np.uint8)).save(d / "figure.png")
    (d / "labels.json").write_text(json.dumps({"origin": list(origin), "scale": scale, "parts": parts}), encoding="utf-8")
    if other is not None:
        Image.fromarray(np.where(other, 255, 0).astype(np.uint8)).save(d / "other.png")
    return d


def part(pid, kind="prop", thin=False):
    return {"id": pid, "name": pid, "kind": kind, "thin": thin}


def subject(sid, mask, kind, parts, name=None, scale=2):
    return {"id": sid, "name": name or sid, "kind": kind, "box": box_of(mask, scale), "parts": [{"id": p["id"]} for p in parts]}


def read(p, mode=None):
    with Image.open(p) as im:
        return np.asarray(im.convert(mode) if mode else im).copy()


def cover(model, size=(W, H)):
    out = np.zeros((size[1], size[0]), dtype=bool)
    for s in model["shapes"]:
        out |= sp.raster(s, size)
    return out


class FakeLLM:
    """Stands in for reelgen.llm.LLM: records calls, answers from a queue, honours `validate` like the real one."""

    def __init__(self, *answers):
        self.queue = list(answers)
        self.calls: list[dict] = []

    def ask(self, name, variables, *, schema=None, images=(), model=None, effort=None, max_tokens=None,
            validate=None, retries=0):
        for p in images:
            assert Path(p).exists(), f"image {p} is gone at call time"
        self.calls.append({"name": name, "variables": variables, "schema": schema, "images": list(images),
                           "model": model, "validate": validate})
        answer = self.queue.pop(0)
        data = answer(name, variables) if callable(answer) else answer
        if validate is not None:
            validate(data)
        return data


def bitten_edge(tmp_path):
    """A blue tank in front of a clown's brown coat; the clown's white gloves (a disc) lie over the tank's left edge."""
    tank = np.zeros((H, W), dtype=bool)
    tank[130:300, 90:250] = True
    glove = disc(H, W, 90, 215, 45)
    coat = np.zeros((H, W), dtype=bool)
    coat[70:350, 30:270] = True
    rgb = canvas()
    rgb[coat] = BROWN
    rgb[tank] = BLUE
    rgb[glove] = WHITE
    tank_lab = np.where(tank & ~glove, 1, 0)
    clown_lab = np.where(glove, 2, np.where(coat & ~tank, 1, 0))
    tp, cpts = [part("body")], [part("coat", "clothing"), part("gloves", "hand")]
    folders = {"tank": folder(tmp_path, "tank", rgb, tank_lab, tp), "clown": folder(tmp_path, "clown", rgb, clown_lab, cpts)}
    subjects = [subject("tank", tank, "prop", tp), subject("clown", coat, "character", cpts)]
    overlaps = [{"front": "tank", "behind": "clown", "see_through": False, "held_by": "clown",
                 "front_parts": ["gloves"], "why": ""}]
    return folders, subjects, overlaps, {"tank": tank, "glove": glove, "coat": coat}


def see_through_scene(tmp_path, top=190, bottom=300, translucent=True):
    """A black creature with a purple-tinted cloud drawn over the band between `top` and `bottom`."""
    creature = np.zeros((H, W), dtype=bool)
    creature[60:340, 60:240] = True
    cloud = np.zeros((H, W), dtype=bool)
    cloud[top:bottom, 20:280] = True
    both = creature & cloud
    rgb = canvas()
    rgb[creature] = BLACK
    rgb[cloud] = (200, 180, 230)
    rgb[both] = PURPLE
    cr, cl = [part("body", "torso")], [part("fog", "other")]
    folders = {"creature": folder(tmp_path, "creature", rgb, np.where(creature, 1, 0), cr),
               "cloud": folder(tmp_path, "cloud", rgb, np.where(cloud, 1, 0), cl)}
    subjects = [subject("creature", creature, "character", cr), subject("cloud", cloud, "prop", cl)]
    overlaps = [{"front": "cloud", "behind": "creature", "see_through": translucent, "held_by": None,
                 "front_parts": [], "why": ""}]
    return folders, subjects, overlaps, {"creature": creature, "cloud": cloud, "both": both}


# ---- A. pure helpers -----------------------------------------------------------------------------------------------
def test_touching_pairs_pairs_boxes_that_meet_and_skips_the_background():
    subjects = [{"id": "a", "kind": "prop", "box": [0, 0, 50, 50]},
                {"id": "b", "kind": "prop", "box": [45, 45, 100, 100]},          # overlaps a
                {"id": "c", "kind": "prop", "box": [200, 200, 240, 240]},        # far from both
                {"id": "bg", "kind": "background", "box": [0, 0, 300, 300]}]     # meets everything, is in no pair
    assert cp.touching_pairs(subjects) == [("a", "b")]


def test_touching_pairs_grows_boxes_a_little_so_a_hairline_gap_still_counts():
    subjects = [{"id": "a", "kind": "prop", "box": [0, 0, 50, 50]}, {"id": "b", "kind": "prop", "box": [51, 0, 100, 50]}]
    assert cp.touching_pairs(subjects) == [("a", "b")]


SUBJ = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
ASKED = [("a", "b"), ("b", "c")]


def row(a, b, front, held_by="none", **kw):
    return {"a": a, "b": b, "front": front, "see_through": False, "held_by": held_by, "front_parts": [], "why": "", **kw}


def test_check_overlaps_accepts_a_full_answer_and_ignores_pairs_nobody_asked_about():
    check = cp.check_overlaps(ASKED, SUBJ)
    check({"pairs": [row("a", "b", "a"), row("c", "b", "none"), row("a", "c", "a", held_by="c")]})   # a/c was not asked


def test_check_overlaps_names_a_missing_pair():
    check = cp.check_overlaps(ASKED, SUBJ)
    with pytest.raises(ValueError) as e:
        check({"pairs": [row("a", "b", "a")]})
    assert "b" in str(e.value) and "c" in str(e.value) and "no answer" in str(e.value)


def test_check_overlaps_rejects_a_pair_answered_twice():
    check = cp.check_overlaps(ASKED, SUBJ)
    with pytest.raises(ValueError, match="answered twice"):
        check({"pairs": [row("a", "b", "a"), row("b", "a", "b"), row("b", "c", "c")]})


def test_check_overlaps_rejects_a_front_that_is_neither_id_nor_none():
    check = cp.check_overlaps(ASKED, SUBJ)
    with pytest.raises(ValueError, match="`front` must be"):
        check({"pairs": [row("a", "b", "c"), row("b", "c", "none")]})


def test_check_overlaps_rejects_held_by_with_front_none():
    check = cp.check_overlaps(ASKED, SUBJ)
    with pytest.raises(ValueError, match="`front` cannot be `none`"):
        check({"pairs": [row("a", "b", "none", held_by="a"), row("b", "c", "none")]})


def test_check_overlaps_rejects_a_non_list():
    with pytest.raises(ValueError):
        cp.check_overlaps(ASKED, SUBJ)({"pairs": "nope"})


def test_relate_turns_overlaps_into_facts_per_subject():
    subjects = [{"id": i} for i in ("tank", "clown", "cloud", "creature", "lonely")]
    overlaps = [{"front": "tank", "behind": "clown", "see_through": False, "held_by": "clown", "front_parts": ["gloves"]},
                {"front": "cloud", "behind": "creature", "see_through": True, "held_by": None, "front_parts": []}]
    rel = cp.relate(subjects, overlaps)
    assert set(rel) == {s["id"] for s in subjects}
    for facts in rel.values():
        assert set(facts) == {"in_front_of", "behind", "held_by", "held_with", "holds"}
    assert rel["tank"]["in_front_of"] == ["clown"] and rel["tank"]["held_by"] == "clown"
    assert rel["tank"]["held_with"] == ["gloves"]
    assert rel["clown"]["behind"] == ["tank"] and rel["clown"]["holds"] == ["tank"]
    assert rel["cloud"]["in_front_of"] == ["creature"] and rel["creature"]["behind"] == ["cloud"]
    assert rel["creature"]["held_by"] is None and rel["lonely"] == {"in_front_of": [], "behind": [], "held_by": None,
                                                                   "held_with": [], "holds": []}


def test_relate_skips_overlaps_with_unknown_subjects():
    rel = cp.relate([{"id": "a"}], [{"front": "a", "behind": "ghost", "held_by": None, "front_parts": []}])
    assert rel["a"]["in_front_of"] == []


def test_place_moves_a_map_into_another_crop_and_zero_fills_the_rest():
    arr = np.zeros((6, 8), dtype=np.uint8)
    arr[1:3, 3:5] = 5
    out = cp.place(arr, [10, 20], 2, [9, 19], 2, (20, 20))
    assert out.shape == (20, 20)
    want = np.zeros((20, 20), dtype=np.uint8)
    want[3:5, 5:7] = 5                                       # one clean px at scale 2 = two crop px down and right
    assert (out == want).all()


def test_place_clips_what_falls_outside_and_resizes_between_scales():
    arr = np.zeros((4, 4), dtype=np.uint8)
    arr[1:3, 1:3] = 7
    out = cp.place(arr, [0, 0], 2, [0, 0], 4, (8, 8))        # scale 2 -> 4: every pixel becomes 2 x 2
    want = np.zeros((8, 8), dtype=np.uint8)
    want[2:6, 2:6] = 7
    assert (out == want).all()
    shifted = cp.place(arr, [-1, -1], 2, [0, 0], 2, (6, 6))  # moved 2 px up-left: the block's corner goes off the top left
    assert shifted[:, :].sum() == 7 * 1 and shifted[0, 0] == 7


def test_place_between_two_crops_with_different_origins():
    arr = np.zeros((20, 20), dtype=np.uint8)
    arr[4:8, 4:8] = 3
    out = cp.place(arr, [50, 60], 2, [48, 55], 2, (40, 40))
    ys, xs = np.nonzero(out)
    assert (ys.min(), ys.max(), xs.min(), xs.max()) == (4 + 10, 7 + 10, 4 + 4, 7 + 4)
    assert (out[ys.min():ys.max() + 1, xs.min():xs.max() + 1] == 3).all() and (out > 0).sum() == 16


def test_nearest_pixel_is_a_true_pixel_at_the_minimum_city_block_distance():
    rng = np.random.default_rng(7)
    src = rng.random((30, 40)) < 0.04
    src[0, 0] = True                                         # make sure there is at least one
    sy, sx = cp.nearest_pixel(src)
    assert sy.shape == src.shape and sx.shape == src.shape
    ty, tx = np.nonzero(src)
    for y in range(src.shape[0]):
        for x in range(src.shape[1]):
            best = int((np.abs(ty - y) + np.abs(tx - x)).min())
            assert src[sy[y, x], sx[y, x]]
            assert abs(int(sy[y, x]) - y) + abs(int(sx[y, x]) - x) == best


def two_bars(l1=1, l2=1):
    labels = np.zeros((120, 180), dtype=np.uint8)
    labels[20:100, 10:60] = l1
    labels[20:100, 120:170] = l2
    front = np.zeros(labels.shape, dtype=bool)
    front[5:115, 60:120] = True                              # sticks out above and below the bars
    return labels, front


def test_hidden_parts_joins_two_bars_under_an_occluder_but_not_beyond_their_ends():
    labels, front = two_bars()
    grows = np.array([False, True])
    hidden, p = cp.hidden_parts(labels, front, grows)
    assert hidden[28:92, 66:114].all() and (p[28:92, 66:114] == 1).all()
    assert not hidden[5:14, 60:120].any() and not hidden[106:115, 60:120].any()     # the free ends stay cut
    assert not hidden[labels > 0].any()                                            # only the occluder's pixels are hidden


def test_hidden_parts_gives_the_part_further_back_when_the_two_ends_differ():
    labels, front = two_bars(1, 2)
    hidden, p = cp.hidden_parts(labels, front, np.array([False, True, True]))
    assert hidden[28:92, 66:114].all() and (p[28:92, 66:114] == 1).all()
    labels, front = two_bars(2, 1)                           # swapped sides: still the lower value
    hidden, p = cp.hidden_parts(labels, front, np.array([False, True, True]))
    assert (p[28:92, 66:114] == 1).all()


def test_hidden_parts_leaves_the_area_open_when_the_part_may_not_grow():
    labels, front = two_bars()
    hidden, p = cp.hidden_parts(labels, front, np.array([False, False]))
    assert hidden[28:92, 66:114].all() and (p[28:92, 66:114] == 0).all()
    # only one of the two parts may grow: the one that may
    labels, front = two_bars(1, 2)
    hidden, p = cp.hidden_parts(labels, front, np.array([False, False, True]))
    assert hidden[28:92, 66:114].all() and (p[28:92, 66:114] == 2).all()


def test_hidden_parts_marks_pixels_seen_through_as_hidden_with_their_own_label():
    labels = np.zeros((120, 180), dtype=np.uint8)
    labels[10:110, 20:100] = 1
    labels[10:110, 100:160] = 2
    front = np.zeros(labels.shape, dtype=bool)
    front[30:90, 60:140] = True
    seen = front & (labels > 0)
    hidden, p = cp.hidden_parts(labels, front, np.array([False, True, True]), seen=seen)
    assert hidden[30:90, 60:140].all()
    assert (p[40:80, 66:94] == 1).all() and (p[40:80, 106:134] == 2).all()           # their own label, not a guess
    assert not hidden[10:25, 20:160].any()


# ---- B. find_overlaps ----------------------------------------------------------------------------------------------
def screenshot(tmp_path, w=260, h=260):
    p = Path(tmp_path) / "clean.png"
    Image.fromarray(canvas(WHITE, h, w)).save(p)
    return p


def overlap_subjects():
    return [{"id": "a", "name": "clown", "kind": "character", "box": [10, 10, 60, 60], "parts": [{"id": "hand"}, {"id": "coat"}]},
            {"id": "b", "name": "tank", "kind": "prop", "box": [50, 50, 100, 100], "parts": [{"id": "body"}]},
            {"id": "c", "name": "sign", "kind": "type", "box": [200, 200, 240, 240], "parts": []},
            {"id": "bg", "name": "wall", "kind": "background", "box": [0, 0, 260, 260], "parts": []}]


def test_find_overlaps_asks_once_and_cleans_the_answer(tmp_path):
    ans = {"pairs": [{"a": "a", "b": "b", "front": "b", "see_through": True, "held_by": "a",
                      "front_parts": ["hand", "ghost"], "why": "gripping"}]}
    llm = FakeLLM(ans)
    out = cp.find_overlaps(screenshot(tmp_path), overlap_subjects(), llm=llm, model="m")
    assert len(llm.calls) == 1
    call = llm.calls[0]
    assert call["name"] == "studio_trace_overlaps" and call["schema"] is cp.OVERLAPS_SCHEMA and callable(call["validate"])
    assert len(call["images"]) == 2 and call["model"] == "m"
    prompt = (ROOT / "prompts" / "studio_trace_overlaps.md").read_text(encoding="utf-8")
    assert set(re.findall(r"\{\{(\w+)\}\}", prompt)) == set(call["variables"])
    assert "`a`" in call["variables"]["pairs"] and call["variables"]["count"] == "1"
    assert "wall" not in call["variables"]["subjects"]                                    # the background is never asked
    assert out == [{"front": "b", "behind": "a", "see_through": True, "held_by": "a", "front_parts": ["hand"], "why": "gripping"}]


def test_find_overlaps_drops_none_pairs_and_turns_held_by_none_into_none(tmp_path):
    subjects = overlap_subjects()
    subjects.append({"id": "d", "name": "post", "kind": "prop", "box": [205, 205, 250, 250], "parts": [{"id": "p"}]})
    ans = {"pairs": [{"a": "a", "b": "b", "front": "a", "see_through": False, "held_by": "none", "front_parts": [], "why": "x"},
                     {"a": "c", "b": "d", "front": "none", "see_through": False, "held_by": "none", "front_parts": [], "why": "y"}]}
    out = cp.find_overlaps(screenshot(tmp_path), subjects, llm=FakeLLM(ans), model="m")
    assert [(o["front"], o["behind"], o["held_by"]) for o in out] == [("a", "b", None)]


def test_find_overlaps_without_touching_boxes_never_calls_the_llm(tmp_path):
    subjects = [{"id": "a", "kind": "prop", "box": [0, 0, 20, 20], "parts": []},
                {"id": "b", "kind": "prop", "box": [200, 200, 240, 240], "parts": []}]
    llm = FakeLLM()
    assert cp.find_overlaps(screenshot(tmp_path), subjects, llm=llm, model="m") == []
    assert llm.calls == []


def test_find_overlaps_raises_when_the_answer_skips_a_pair(tmp_path):
    subjects = overlap_subjects()
    subjects.append({"id": "d", "name": "post", "kind": "prop", "box": [205, 205, 250, 250], "parts": []})
    skip = {"pairs": [{"a": "a", "b": "b", "front": "a", "see_through": False, "held_by": "none", "front_parts": [], "why": ""}]}
    with pytest.raises(ValueError, match="no answer"):
        cp.find_overlaps(screenshot(tmp_path), subjects, llm=FakeLLM(skip), model="m")


# ---- C. complete_subject -------------------------------------------------------------------------------------------
def test_a_bitten_edge_is_carried_on_under_the_glove(tmp_path):
    folders, subjects, overlaps, m = bitten_edge(tmp_path)
    tank, glove = m["tank"], m["glove"]
    done = cp.complete_subject("tank", subjects, folders, overlaps, tmp_path / "out")
    hid = read(done["files"]["hidden"], "L")
    assert set(np.unique(hid)) <= {0, 128, 255}
    area = glove & tank
    assert (hid[area] == 255).mean() >= 0.85
    outside = glove & ~grow(tank, 4)
    assert (hid[outside] == 0).all()
    assert done["hidden"] == pytest.approx(area.sum() / tank.sum(), abs=0.03)
    assert done["filled"] == 1.0 and done["flag"] is None and done["open"] == 0
    assert done["by"][0]["id"] == "clown"
    assert re.match(r"\d+% ", done["line"]) and "was behind the" in done["line"]
    assert cover(done["model"])[tank].mean() >= 0.97
    # the carried-on piece is its own, flagged shape and stays inside the hidden area
    hidden_area = hid > 0
    guessed = [s for s in done["model"]["shapes"] if s.get("guessed")]
    assert guessed
    for s in guessed:
        assert (sp.raster(s, (W, H)) & ~grow(hidden_area, 4)).sum() == 0
    core = shrink(hidden_area, 4)
    for s in done["model"]["shapes"]:
        if not s.get("guessed"):
            assert (sp.raster(s, (W, H)) & core).sum() <= 0.05 * core.sum()
    saved = json.loads((tmp_path / "out" / "complete.json").read_text(encoding="utf-8"))
    assert saved == {k: v for k, v in done.items() if k not in ("model", "files")}
    for k in ("hidden", "crop", "labels", "figure", "extend"):
        assert Path(done["files"][k]).is_file()
    assert Path(done["files"]["extend"]).name == "complete_extend.png" and Path(done["files"]["crop"]).name == "complete_crop.png"


def test_what_is_behind_the_tank_is_filled_with_the_coat_and_never_the_glove(tmp_path):
    folders, subjects, overlaps, m = bitten_edge(tmp_path)
    tank, glove = m["tank"], m["glove"]
    done = cp.complete_subject("clown", subjects, folders, overlaps, tmp_path / "out")
    hid = read(done["files"]["hidden"], "L")
    ext, lab = read(done["files"]["extend"]), read(done["files"]["labels"])
    seen_tank = tank & ~glove
    assert (hid[seen_tank][::7] == 255).mean() >= 0.95                      # the whole tank lies between coat on both sides
    assert (hid[glove] == 0).all()                                          # the glove is the clown's own, never hidden
    assert (ext[tank & ~glove] == 1).mean() >= 0.95                         # the coat (label 1) carries on
    assert (ext == 2).sum() == 0                                           # no hidden pixel was given to the gloves
    assert ((lab == 2) == glove).all()                                      # and the gloves label sits only where it was


def test_a_lost_corner_is_not_grown_back_and_is_flagged(tmp_path):
    L = 240
    card = np.zeros((H, W), dtype=bool)
    card[60:60 + L, 40:40 + L] = True
    inset = np.zeros((H, W), dtype=bool)
    s = 158
    inset[60 + L - s:60 + L, 40:40 + s] = True                              # the bottom-left corner
    rgb = canvas()
    rgb[card] = BLUE
    rgb[inset] = (230, 200, 40)
    cpart, ipart = [part("body")], [part("face")]
    folders = {"card": folder(tmp_path, "card", rgb, np.where(card & ~inset, 1, 0), cpart),
               "inset": folder(tmp_path, "inset", rgb, np.where(inset, 1, 0), ipart)}
    subjects = [subject("card", card, "prop", cpart), subject("inset", inset, "prop", ipart)]
    overlaps = [{"front": "inset", "behind": "card", "see_through": False, "held_by": None, "front_parts": [], "why": ""}]
    done = cp.complete_subject("card", subjects, folders, overlaps, tmp_path / "out")
    hid = read(done["files"]["hidden"], "L") > 0
    assert not hid[60 + L - 12:60 + L, 40:40 + 12].any()                    # the true corner (bottom-left) stays lost
    assert hid[60 + L - 70:60 + L - 40, 40 + 100:40 + 130].any()            # the triangle beside the diagonal is hidden
    assert done["chord"] >= cp.TOO_CHORD and done["flag"].startswith("cut off")


def test_pixels_seen_through_a_cloud_are_hidden_and_drawn_in_the_creatures_own_black(tmp_path):
    folders, subjects, overlaps, m = see_through_scene(tmp_path)
    both = m["both"]
    done = cp.complete_subject("creature", subjects, folders, overlaps, tmp_path / "out")
    assert done["seen_through"] > 0 and done["covered"] == pytest.approx(0, abs=0.01)
    assert (read(done["files"]["hidden"], "L")[both] == 255).all()
    inside = shrink(both, 4)
    touching = [s for s in done["model"]["shapes"] if (sp.raster(s, (W, H)) & inside).sum() > 0.5 * inside.sum()]
    assert touching
    for s in touching:
        assert not s["fill"].startswith("url"), s["fill"]
        assert max(abs(c - b) for c, b in zip(sp.hex_rgb(s["fill"]), BLACK)) <= 30
    assert all(max(abs(c - b) for c, b in zip(sp.hex_rgb(s["fill"]), PURPLE)) > 30
               for s in done["model"]["shapes"] if not s["fill"].startswith("url"))


def test_the_same_overlap_counts_as_covered_when_the_front_is_solid(tmp_path):
    folders, subjects, overlaps, m = see_through_scene(tmp_path, translucent=False)
    done = cp.complete_subject("creature", subjects, folders, overlaps, tmp_path / "out")
    assert done["covered"] > 0.05 and done["seen_through"] == pytest.approx(0, abs=0.01)


def test_lettering_without_a_label_map_is_repainted_from_the_body(tmp_path):
    body = np.zeros((H, W), dtype=bool)
    body[60:340, 40:260] = True
    bars = np.zeros((H, W), dtype=bool)
    for x in (80, 140, 200):
        bars[150:210, x:x + 10] = True
    rgb = canvas()
    rgb[body] = (200, 50, 50)
    rgb[bars] = (250, 250, 20)                                               # the lettering's colour
    bp = [part("body", "torso")]
    folders = {"body": folder(tmp_path, "body", rgb, np.where(body & ~bars, 1, 0), bp, other=bars)}
    title = {"id": "title", "name": "title", "kind": "type", "box": [35, 70, 115, 110], "parts": []}
    subjects = [subject("body", body, "prop", bp), title]
    overlaps = [{"front": "title", "behind": "body", "see_through": False, "held_by": None, "front_parts": [], "why": ""}]
    done = cp.complete_subject("body", subjects, folders, overlaps, tmp_path / "out")
    core = shrink(bars, 1)
    assert (read(done["files"]["hidden"], "L")[core] == 255).mean() >= 0.95
    lab, crop = read(done["files"]["labels"]), read(done["files"]["crop"])
    assert (lab[core] == 1).mean() >= 0.95                                    # narrow pieces are repainted and count as seen
    assert np.abs(crop[core].astype(int) - np.array([200, 50, 50])).max() <= 20
    assert done["by"][0]["id"] == "title"


def test_nothing_in_front_returns_the_plain_model(tmp_path):
    folders, subjects, _, m = bitten_edge(tmp_path)
    done = cp.complete_subject("tank", subjects, folders, [], tmp_path / "out")
    assert done["hidden"] == 0 and done["filled"] == 1.0 and done["flag"] is None
    assert done["line"] == "nothing stood in front of it"
    assert not any(s.get("guessed") for s in done["model"]["shapes"])
    d = Path(folders["tank"])
    plain = tidy.build_model(d / "crop.png", d / "labels.png", d / "figure.png", [part("body")])
    assert len(done["model"]["shapes"]) == len(plain["shapes"])


def test_a_subject_mostly_seen_through_is_flagged_too_hidden(tmp_path):
    folders, subjects, overlaps, _ = see_through_scene(tmp_path, top=120, bottom=340)
    done = cp.complete_subject("creature", subjects, folders, overlaps, tmp_path / "out")
    assert done["hidden"] > cp.TOO_HIDDEN and done["flag"].startswith("too hidden")


def test_a_subject_mostly_covered_is_flagged_too_hidden(tmp_path):
    folders, subjects, overlaps, _ = see_through_scene(tmp_path, top=100, bottom=320, translucent=False)
    done = cp.complete_subject("creature", subjects, folders, overlaps, tmp_path / "out")
    assert done["covered"] >= cp.TOO_COVERED and done["flag"].startswith("too hidden")


def test_complete_subject_needs_a_folder(tmp_path):
    folders, subjects, overlaps, _ = bitten_edge(tmp_path)
    with pytest.raises(ValueError, match="no label map"):
        cp.complete_subject("ghost", subjects, folders, overlaps, tmp_path / "out")


def test_two_subjects_with_different_crop_origins_still_line_up(tmp_path):
    """Tank crop starts at screenshot (30, 20), the clown's at (10, 10): `place` moves one map into the other."""
    folders0, subjects, overlaps, m = bitten_edge(tmp_path / "base")
    tank, glove, coat = m["tank"], m["glove"], m["coat"]
    ox, oy = 30, 20                                                      # screenshot px; crop px offset = 2 * origin
    full = canvas(WHITE, H + 400, W + 400)                               # one big "screenshot" at scale 2
    full[2 * 10:2 * 10 + H, 2 * 10:2 * 10 + W] = read(Path(folders0["clown"]) / "crop.png")

    def crop_at(origin, size):
        x0, y0 = 2 * origin[0], 2 * origin[1]
        return full[y0:y0 + size[1], x0:x0 + size[0]].copy()

    clown_origin, tank_origin = (10, 10), (ox, oy)
    # the tank's crop is a smaller window (260 x 200 crop px) cut from the same picture
    tw, th = 260, 200
    rgb_t = crop_at(tank_origin, (tw, th))
    tank_lab_full = np.zeros(full.shape[:2], dtype=np.uint8)
    tank_lab_full[2 * 10:2 * 10 + H, 2 * 10:2 * 10 + W] = np.where(tank & ~glove, 1, 0)
    tank_lab = tank_lab_full[2 * oy:2 * oy + th, 2 * ox:2 * ox + tw]
    tp = [part("body")]
    clown_folder = folder(tmp_path / "x", "clown", crop_at(clown_origin, (W, H)), read(Path(folders0["clown"]) / "labels.png"),
                          [part("coat", "clothing"), part("gloves", "hand")], origin=clown_origin)
    tank_folder = folder(tmp_path / "x", "tank", rgb_t, tank_lab, tp, origin=tank_origin)
    subjects = [{"id": "tank", "name": "tank", "kind": "prop", "box": [ox + 10, oy + 10, ox + 130, oy + 100], "parts": [{"id": "body"}]},
                subjects[1]]
    placed = cp.place(read(Path(clown_folder) / "labels.png"), list(clown_origin), 2, list(tank_origin), 2, (tw, th))
    shifted_glove = placed == 2
    assert shifted_glove.sum() > 0
    done = cp.complete_subject("tank", subjects, {"tank": tank_folder, "clown": clown_folder}, overlaps, tmp_path / "out")
    hid = read(done["files"]["hidden"], "L")
    assert hid.shape == (th, tw)
    rows, cols = np.nonzero(hid == 255)
    assert len(rows) > 500                                                # the glove's bite was found through the shift
    assert shifted_glove[rows, cols].mean() >= 0.95                        # and it lies on the glove, in the tank's crop


def test_other_mask_reads_other_png_and_is_none_without_answers(tmp_path):
    bars = np.zeros((40, 60), dtype=bool)
    bars[10:20, 5:15] = True
    d = folder(tmp_path, "a", canvas(WHITE, 40, 60), np.ones((40, 60)), [part("body")], other=bars)
    got = cp.other_mask(d)
    assert got.dtype == bool and (got == bars).all()
    bare = folder(tmp_path, "b", canvas(WHITE, 40, 60), np.ones((40, 60)), [part("body")])
    assert cp.other_mask(bare) is None


# ---- D. around the model -------------------------------------------------------------------------------------------
def flat_blue_model(tmp_path):
    rgb = canvas(WHITE, 200, 240)
    rgb[40:160, 30:210] = BLUE
    lab = np.where(rgb[:, :, 0] == BLUE[0], 1, 0)
    d = folder(tmp_path, "flat", rgb, lab, [part("body")])
    model = tidy.build_model(d / "crop.png", d / "labels.png", d / "figure.png", [part("body")])
    return model, (240, 200)


def test_split_guessed_cuts_a_shape_at_the_guessed_area(tmp_path):
    model, size = flat_blue_model(tmp_path)
    assert len(model["shapes"]) == 1
    orig = sp.raster(model["shapes"][0], size)
    guessed = np.zeros((size[1], size[0]), dtype=bool)
    guessed[:, :120] = True                                              # the left half of the rectangle
    out = cp.split_guessed(model, guessed)
    assert len(out["shapes"]) == 2
    flags = [bool(s.get("guessed")) for s in out["shapes"]]
    assert flags == [True, False]                                        # the guessed piece goes first (drawn under)
    for s in out["shapes"]:
        assert (s["part"], s["role"], s["fill"]) == (model["shapes"][0]["part"], model["shapes"][0]["role"], model["shapes"][0]["fill"])
    rasters = [sp.raster(s, size) for s in out["shapes"]]
    union = rasters[0] | rasters[1]
    assert (union & orig).sum() / (union | orig).sum() >= 0.95
    assert (rasters[0] & ~grow(guessed, 4)).sum() == 0
    assert out["stats"]["paths"] == len(out["shapes"])


def test_split_guessed_flags_a_wholly_hidden_shape_without_cutting_and_ignores_an_empty_mask(tmp_path):
    model, size = flat_blue_model(tmp_path)
    everything = np.ones((size[1], size[0]), dtype=bool)
    out = cp.split_guessed(model, everything)
    assert len(out["shapes"]) == 1 and out["shapes"][0]["guessed"] is True
    assert out["shapes"][0]["d"] == model["shapes"][0]["d"]
    assert cp.split_guessed(model, np.zeros((size[1], size[0]), dtype=bool)) is model


def test_build_model_extend_carries_a_part_on_over_extra_pixels(tmp_path):
    rgb = canvas(WHITE, 160, 240)
    rgb[30:130, 20:100] = BLUE
    lab = np.where(rgb[:, :, 0] == BLUE[0], 1, 0)
    d = folder(tmp_path, "e", rgb, lab, [part("body")])
    extra = np.zeros((160, 240), dtype=np.uint8)
    extra[30:130, 100:150] = 1                                           # where the part carries on behind something
    Image.fromarray(extra).save(d / "extend.png")
    asked = np.zeros((160, 240), dtype=bool)
    asked[30:130, 100:150] = True

    def base_cover(model):
        return max(sp.raster(s, (240, 160))[asked].mean() for s in model["shapes"] if s["role"] == "base")

    parts = [part("body")]
    plain = tidy.build_model(d / "crop.png", d / "labels.png", d / "figure.png", parts)
    longer = tidy.build_model(d / "crop.png", d / "labels.png", d / "figure.png", parts, extend=d / "extend.png")
    assert base_cover(plain) < 0.05
    assert base_cover(longer) > 0.8
