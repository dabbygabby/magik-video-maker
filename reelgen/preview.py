"""Measure and preview character SVGs in HyperFrames' Chrome (the same engine the real renders use)."""
from __future__ import annotations

import html
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from reelgen import render
from reelgen.config import ROOT
from reelgen.job import StageError
from reelgen.svgkit import REQUIRED_PARTS, inline_svg

W, H = 1080, 1920

_MEASURE_JS = """
const PARTS = %PARTS%;
const out = {};
document.querySelectorAll('svg[data-char]').forEach(svg => {
  const id = svg.getAttribute('data-char');
  const svgCTM = svg.getCTM();
  const inv = svgCTM ? svgCTM.inverse() : new DOMMatrix();
  const box = (el) => {
    const b = el.getBBox();
    const m = inv.multiply(el.getCTM());
    const pts = [[b.x, b.y], [b.x + b.width, b.y], [b.x, b.y + b.height], [b.x + b.width, b.y + b.height]]
      .map(([x, y]) => [m.a * x + m.c * y + m.e, m.b * x + m.d * y + m.f]);
    const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
    const x0 = Math.min(...xs), y0 = Math.min(...ys);
    return [x0, y0, Math.max(...xs) - x0, Math.max(...ys) - y0].map(v => Math.round(v * 100) / 100);
  };
  const r = {parts: {}, pivots: {}};
  try {
    r.bbox = box(svg.querySelector('#' + id + '-body'));
    ['body','head','arm-l','arm-r'].forEach(p => { const el = svg.querySelector('#' + id + '-' + p);
      const v = el && (el.getAttribute('data-pivot') || '').trim().split(/[\\s,]+/).map(Number);
      if (v && v.length >= 2 && !isNaN(v[0]) && !isNaN(v[1])) r.pivots[p] = [v[0], v[1]]; });
    PARTS.forEach(p => { const el = svg.querySelector('#' + id + '-' + p); r.parts[p] = el ? box(el) : null; });
  } catch (e) { r.error = String(e); }
  out[id] = r;
});
document.getElementById('out').textContent = JSON.stringify(out);
"""


def _run_chrome(cfg: dict, page: Path, timeout: float = 60, extra: list[str] | None = None,
                budget: int = 3000) -> str:
    chrome = render.browser_path(cfg)
    with tempfile.TemporaryDirectory(prefix="reelgen-chrome-") as ud:
        cmd = [chrome, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
               "--allow-file-access-from-files", f"--user-data-dir={ud}", f"--virtual-time-budget={budget}",
               *(extra or []), "--dump-dom", f"file://{page}"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired as e:
            raise StageError(f"browser timed out after {timeout:.0f}s measuring SVGs") from e
    if p.returncode != 0 or not p.stdout.strip():
        raise StageError(f"browser failed (exit {p.returncode}):\n{(p.stderr or '').strip()[-1500:]}")
    return p.stdout


def measure_svgs(cfg: dict, svgs: dict[str, str], viewboxes: dict[str, tuple] | None = None) -> dict[str, dict]:
    """{char_id: {"bbox": [x,y,w,h], "parts": {part: [x,y,w,h]|None}}} in viewBox units."""
    vbs = viewboxes or {}
    body = "\n".join(
        f'<div style="position:absolute;left:0;top:0">'
        f'{inline_svg(t, cid, width=vbs.get(cid, (600, 900))[0], height=vbs.get(cid, (600, 900))[1], **{"data-char": cid})}</div>'
        for cid, t in svgs.items())
    page = (f'<!doctype html><html><head><meta charset="utf-8"><style>body{{margin:0}}</style></head><body>'
            f'{body}<pre id="out"></pre><script>{_MEASURE_JS.replace("%PARTS%", json.dumps(REQUIRED_PARTS))}</script>'
            f'</body></html>')
    with tempfile.TemporaryDirectory(prefix="reelgen-measure-") as d:
        f = Path(d) / "measure.html"
        f.write_text(page, encoding="utf-8")
        dom = _run_chrome(cfg, f.resolve())
    a, b = dom.find('<pre id="out">'), dom.find("</pre>", dom.find('<pre id="out">'))
    if a < 0 or b < 0:
        raise StageError("measure page produced no output")
    raw = html.unescape(dom[a + len('<pre id="out">'):b]).strip()
    if not raw:
        raise StageError("measure script did not run (empty output)")
    data = json.loads(raw)
    for cid, r in data.items():
        if r.get("error"):
            raise StageError(f"measuring {cid} failed: {r['error']}")
    return data


_COMPOSITION_JS = """
<script>
(function () {
  const SAMPLES = %SAMPLES%;
  const out = document.getElementById('reelgen-measure-out');
  const box = (el) => { if (!el) return null; const r = el.getBoundingClientRect();
    return [r.x, r.y, r.width, r.height].map(v => Math.round(v * 10) / 10); };
  const opacity = (el) => { let o = 1; for (let e = el; e && e.nodeType === 1; e = e.parentElement)
    { const v = parseFloat(getComputedStyle(e).opacity); if (!isNaN(v)) o *= v; } return Math.round(o * 1000) / 1000; };
  const run = () => {
    const res = [];
    try {
      const tl = window.__timelines && window.__timelines['main'];
      SAMPLES.forEach(([t, shot, cids]) => {
        if (tl) tl.seek(t, false);
        const chars = {};
        cids.forEach(cid => {
          const actor = document.getElementById(shot + '-' + cid);
          const head = document.getElementById(shot + '-' + cid + '-head');
          chars[cid] = actor ? {head: box(head), body: box(actor), opacity: opacity(actor)} : null;
        });
        res.push({t: t, shot: shot, chars: chars});
      });
      out.textContent = JSON.stringify({view: [innerWidth, innerHeight], samples: res});
    } catch (e) { out.textContent = JSON.stringify({error: String(e)}); }
  };
  const go = () => setTimeout(run, 50);
  (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(go, go);
})();
</script>
"""


def measure_composition(cfg: dict, project: Path, samples: list[tuple[float, str, list[str]]]) -> list[dict]:
    """Seek the real page's GSAP timeline to each sample and read back where every character's head and actor
    box really are, in 1080x1920 frame px: [{t, shot, chars: {cid: {head, body, opacity} | None}}]."""
    project = Path(project).resolve()
    src = project / "index.html"
    html_text = src.read_text(encoding="utf-8")
    inject = ('<pre id="reelgen-measure-out" style="position:fixed;left:-9999px;top:0"></pre>'
              + _COMPOSITION_JS.replace("%SAMPLES%", json.dumps([[t, sid, list(cids)] for t, sid, cids in samples])))
    page_html = html_text.replace("</body>", inject + "</body>", 1) if "</body>" in html_text else html_text + inject
    tmp = project / "_measure_page.html"
    try:
        tmp.write_text(page_html, encoding="utf-8")
        n = len(samples)
        dom = _run_chrome(cfg, tmp, extra=["--window-size=1080,1920", "--force-device-scale-factor=1",
                                           "--hide-scrollbars"], budget=max(6000, 200 * n),
                          timeout=max(60, 3 * n))
    finally:
        tmp.unlink(missing_ok=True)
    tag = '<pre id="reelgen-measure-out"'
    a = dom.find(tag)
    a = dom.find(">", a) + 1 if a >= 0 else -1
    b = dom.find("</pre>", a) if a >= 0 else -1
    if a < 0 or b < 0:
        raise StageError("measure page produced no output")
    raw = html.unescape(dom[a:b]).strip()
    if not raw:
        raise StageError("measure script did not run (empty output)")
    data = json.loads(raw)
    if data.get("error"):
        raise StageError(f"measuring the composition failed: {data['error']}")
    return data["samples"]


def geometry_problems(measure: dict, scale_hint: float | None = None, viewbox: tuple = (600, 900),
                      min_fill: tuple = ("h", 0.70)) -> list[str]:
    probs: list[str] = []
    vw0, vh0 = float(viewbox[0]), float(viewbox[1])
    vx, vy, vw, vh = 0.0, 0.0, vw0, vh0
    tol = 2.0
    cw, ch = f"{vw0:g}", f"{vh0:g}"
    bb = measure.get("bbox")
    if not bb:
        return ["could not measure the character's bounding box"]
    x, y, w, h = bb
    if x < vx - tol or y < vy - tol or x + w > vx + vw + tol or y + h > vy + vh + tol:
        probs.append(f"character extends outside the {cw}x{ch} canvas (bbox x={x:.0f}..{x + w:.0f}, y={y:.0f}..{y + h:.0f}); "
                     "redraw it smaller or move it inside, including raised-arm resting positions")
    dim, frac = min_fill
    have, total, name = (h, vh0, "tall") if dim == "h" else (w, vw0, "wide")
    need = frac * total
    if have < need - 1e-6:
        probs.append(f"character is only {have:.0f}px {name}; it must be at least {need:.0f}px {name} "
                     f"({frac * 100:.0f}% of the {total:.0f}px canvas), ideally {frac * 100 + 5:.0f}-95%")
    parts = measure.get("parts", {})
    for p in REQUIRED_PARTS:
        pb = parts.get(p)
        if not pb or pb[2] <= 0 or pb[3] <= 0:
            probs.append(f"#{p} has an empty bounding box (nothing visible drawn in it)")
    head, al, ar = parts.get("head"), parts.get("arm-l"), parts.get("arm-r")
    if head and al and ar and head[2] > 0 and al[3] > 0 and ar[3] > 0 and head[1] >= min(al[1], ar[1]):
        probs.append("the head must sit above the arms (head top is not higher than the arms' tops); check the layout")
    for part in ("arm-l", "arm-r"):
        pb, pv = parts.get(part), (measure.get("pivots") or {}).get(part)
        if not pb or not pv or pb[2] <= 0:
            continue
        x, y, w, h = pb
        if not (x - 40 <= pv[0] <= x + w + 40 and y - 40 <= pv[1] <= y + h + 40):
            probs.append(f"#{part} data-pivot {pv[0]:.0f},{pv[1]:.0f} is more than 40px away from the arm's drawing; "
                         "put the pivot at the shoulder joint")
    return probs


# ------------------------------------------------------------------ previews
_CSS = """
@font-face { font-family: "ReelCaption"; src: url("assets/fonts/%FONT%"); font-weight: 800; }
html, body { margin:0; width:1080px; height:1920px; overflow:hidden; background:%GROUND%; }
#root { position:absolute; left:0; top:0; width:1080px; height:1920px; overflow:hidden; background:%GROUND%;
        font-family:"ReelCaption", sans-serif; color:#f3e6d0; }
.sheet { position:absolute; left:0; top:0; width:1080px; height:1920px; overflow:hidden;
         background:radial-gradient(ellipse at 50% 45%, rgba(255,190,110,.10) 0%, rgba(0,0,0,0) 60%), %GROUND%; }
.vig { position:absolute; inset:0; background:radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 45%, rgba(0,0,0,.65) 100%); pointer-events:none; }
.title { position:absolute; left:0; top:36px; width:1080px; text-align:center; font-size:52px; letter-spacing:2px; }
.sub { position:absolute; left:0; top:100px; width:1080px; text-align:center; font-size:26px; opacity:.6; }
.cell { position:absolute; width:500px; height:750px; }
.cell svg { position:absolute; left:0; top:0; }
.lbl { position:absolute; width:540px; text-align:center; font-size:30px; opacity:.85; }
.cname { position:absolute; text-align:center; font-size:36px; }
.floor { position:absolute; left:40px; width:1000px; height:3px; background:rgba(214,140,60,.45); }
"""

_POSES = [
    ("neutral", ""),
    ("talk: half mouth, brows up",
     'gsap.set(q("mouth-closed"), {opacity:0}); gsap.set(q("mouth-half"), {opacity:1}); gsap.set(q("brows"), {y:-10});'),
    ("open mouth + blink",
     'gsap.set(q("mouth-closed"), {opacity:0}); gsap.set(q("mouth-open"), {opacity:1});'
     ' gsap.set(q("eye-l"), {scaleY:0.1, transformOrigin:"50% 50%"}); gsap.set(q("eye-r"), {scaleY:0.1, transformOrigin:"50% 50%"});'),
    ("gesture",
     'gsap.set(q("arm-l"), {rotation:-55, svgOrigin:pv("arm-l")}); gsap.set(q("arm-r"), {rotation:25, svgOrigin:pv("arm-r")});'
     ' gsap.set(q("head"), {rotation:8, svgOrigin:pv("head")});'),
]


def _pose_js(pid: str, pose: str) -> str:
    if not pose:
        return ""
    return (f'(function(){{ const P="{pid}";'
            f' const q=(n)=>document.getElementById(P+"-"+n);'
            f' const pv=(n)=>q(n).getAttribute("data-pivot").trim().split(/[\\s,]+/).slice(0,2).join(" ");'
            f' {pose} }})();')


def _build_preview_project(cfg: dict, bible: dict, svgs: dict[str, str], proj: Path) -> list[str]:
    """Writes the project; returns the sheet order (char ids then 'lineup')."""
    (proj / "assets/vendor").mkdir(parents=True, exist_ok=True)
    (proj / "assets/fonts").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "assets/vendor/gsap.min.js", proj / "assets/vendor/gsap.min.js")
    font = ROOT / cfg["fonts"]["caption_roman"]
    shutil.copy(font, proj / "assets/fonts" / font.name)
    ground = (bible.get("style") or {}).get("ground") or "#120b07"
    chars = {c["id"]: c for c in bible["characters"] if c["id"] in svgs}
    order = list(chars)
    sheets, scripts = [], []

    for i, cid in enumerate(order):
        c = chars[cid]
        cells = []
        for k, (label, pose) in enumerate(_POSES):
            pid = f"{cid}-p{k + 1}"
            col, row = k % 2, k // 2
            left, top = 20 + col * 540, 150 + row * 800
            cells.append(
                f'<div class="cell" style="left:{left}px;top:{top}px">'
                f'{inline_svg(svgs[cid], pid, width=500, height=750)}</div>'
                f'<div class="lbl" style="left:{left - 20}px;top:{top + 758}px">{html.escape(label)}</div>')
            scripts.append(_pose_js(pid, pose))
        sheets.append(
            f'<div class="sheet clip" data-start="{i}" data-duration="1" data-track-index="0">'
            f'<div class="title">{html.escape(str(c.get("name", cid)))}</div>'
            f'<div class="sub">{html.escape(str(c.get("role", "")))}</div>{"".join(cells)}<div class="vig"></div></div>')

    # lineup: crop each figure to its drawn bbox (the 600x900 canvas is mostly empty side space), size the
    # tallest to ~1150 px, keep relative heights from `scale`, stand everyone on one floor line.
    max_scale = max((float(chars[c].get("scale") or 1.0) for c in order), default=1.0) or 1.0
    floor_y, gap, tallest = 1430.0, 40.0, 1150.0
    boxes = {}
    for cid in order:
        bb = ((chars[cid].get("rig") or {}).get("bbox")) or [0, 0, 600, 900]
        x, y, bw, bh = (float(v) for v in bb)
        pad = 8.0
        boxes[cid] = (x - pad, y - pad, bw + 2 * pad, bh + 2 * pad)
    dims = {}
    for cid in order:
        x, y, bw, bh = boxes[cid]
        h = tallest * float(chars[cid].get("scale") or 1.0) / max_scale
        dims[cid] = (h * bw / bh, h)
    total_w = sum(w for w, _ in dims.values()) + gap * (len(order) - 1)
    fit = min(1.0, 1000.0 / total_w) if total_w else 1.0
    cx = (1080.0 - total_w * fit) / 2
    items = []
    for cid in order:
        x, y, bw, bh = boxes[cid]
        w, h = dims[cid][0] * fit, dims[cid][1] * fit
        label_w = max(w, 220.0)
        mid = cx + w / 2
        sc = float(chars[cid].get("scale") or 1.0)
        items.append(
            f'<div style="position:absolute;left:{cx:.1f}px;top:{floor_y - h:.1f}px;width:{w:.1f}px;height:{h:.1f}px">'
            f'{inline_svg(svgs[cid], cid + "-lu", width=f"{w:.1f}", height=f"{h:.1f}", viewBox=f"{x:.1f} {y:.1f} {bw:.1f} {bh:.1f}")}</div>'
            f'<div class="cname" style="left:{mid - label_w / 2:.1f}px;width:{label_w:.1f}px;top:{floor_y + 36}px;'
            f'font-size:30px;line-height:1.15">{html.escape(str(chars[cid].get("name", cid)))}</div>'
            f'<div class="lbl" style="left:{mid - label_w / 2:.1f}px;width:{label_w:.1f}px;top:{floor_y + 120}px;font-size:22px;opacity:.55">'
            f'scale {sc:g}</div>')
        cx += w + gap
    k = len(order)
    sheets.append(
        f'<div class="sheet clip" data-start="{k}" data-duration="1" data-track-index="0">'
        f'<div class="title">Lineup</div><div class="floor" style="top:{floor_y}px"></div>{"".join(items)}'
        f'<div class="vig"></div></div>')

    css = _CSS.replace("%FONT%", font.name).replace("%GROUND%", ground)
    total = len(order) + 1
    page = f"""<!doctype html>
<html><head><meta charset="UTF-8" /><meta name="viewport" content="width=1080, height=1920" />
<title>ReelGen previews</title>
<script src="assets/vendor/gsap.min.js"></script>
<style>{css}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total}" data-width="1080" data-height="1920">
{chr(10).join(sheets)}
</div>
<script>
{chr(10).join(scripts)}
const tl = gsap.timeline({{ paused: true }});
window.__timelines = window.__timelines || {{}};
window.__timelines["main"] = tl;
</script></body></html>
"""
    (proj / "index.html").write_text(page, encoding="utf-8")
    return order + ["lineup"]


def render_previews(cfg: dict, bible: dict, svgs: dict[str, str], out_dir: Path) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    proj, snap = out_dir / "_preview", out_dir / "_snap"
    for d in (proj, snap):
        shutil.rmtree(d, ignore_errors=True)
    names = _build_preview_project(cfg, bible, svgs, proj)
    frames = render.snapshot(cfg, proj, [i + 0.5 for i in range(len(names))], snap)
    if len(frames) != len(names):
        raise StageError(f"preview snapshot returned {len(frames)} frames, expected {len(names)}")
    result: dict[str, Path] = {}
    for name, src in zip(names, frames):
        dest = out_dir / ("lineup.png" if name == "lineup" else f"preview_{name}.png")
        shutil.copy(src, dest)
        result[name] = dest
    shutil.rmtree(proj, ignore_errors=True)
    shutil.rmtree(snap, ignore_errors=True)
    return result


def _build_pose_project(cfg: dict, bible: dict, pose_svgs: dict, proj: Path) -> list[str]:
    """One sheet per character: every pose at the same pixel scale, feet on a shared floor line, names below."""
    (proj / "assets/vendor").mkdir(parents=True, exist_ok=True)
    (proj / "assets/fonts").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "assets/vendor/gsap.min.js", proj / "assets/vendor/gsap.min.js")
    font = ROOT / cfg["fonts"]["caption_roman"]
    shutil.copy(font, proj / "assets/fonts" / font.name)
    ground = (bible.get("style") or {}).get("ground") or "#120b07"
    chars = {c["id"]: c for c in bible["characters"]}
    order = list(pose_svgs)
    s, gap, maxw, top0, label_h = 0.66, 20.0, 1040.0, 150.0, 70.0
    sheets = []
    for i, cid in enumerate(order):
        c = chars.get(cid, {"name": cid})
        rows: list[list] = [[]]
        used = 0.0
        for pose, (svg, vb, gr) in pose_svgs[cid].items():
            w = vb[0] * s
            if rows[-1] and used + gap + w > maxw:
                rows.append([])
                used = 0.0
            used += (gap if rows[-1] else 0) + w
            rows[-1].append((pose, svg, vb, gr, w))
        cells, y = [], top0
        for row in rows:
            gmax = max(g[1] * s for _, _, _, g, _ in row)
            floor = y + gmax
            total_w = sum(r[4] for r in row) + gap * (len(row) - 1)
            x = (1080.0 - total_w) / 2
            cells.append(f'<div class="floor" style="top:{floor:.1f}px"></div>')
            for pose, svg, vb, gr, w in row:
                h = vb[1] * s
                cells.append(
                    f'<div style="position:absolute;left:{x:.1f}px;top:{floor - gr[1] * s:.1f}px;width:{w:.1f}px;height:{h:.1f}px">'
                    f'{inline_svg(svg, f"{cid}-{pose}", width=f"{w:.1f}", height=f"{h:.1f}")}</div>'
                    f'<div class="lbl" style="left:{x + w / 2 - 150:.1f}px;width:300px;top:{floor + 16:.1f}px;font-size:28px">'
                    f'{html.escape(pose)}</div>')
                x += w + gap
            y = floor + 16 + label_h
        sheets.append(
            f'<div class="sheet clip" data-start="{i}" data-duration="1" data-track-index="0">'
            f'<div class="title">{html.escape(str(c.get("name", cid)))}</div>'
            f'<div class="sub">{html.escape(str(c.get("role", ""))[:90])}</div>{"".join(cells)}'
            f'<div class="vig"></div></div>')
    css = _CSS.replace("%FONT%", font.name).replace("%GROUND%", ground)
    page = f"""<!doctype html>
<html><head><meta charset="UTF-8" /><meta name="viewport" content="width=1080, height=1920" />
<title>ReelGen pose sheets</title>
<script src="assets/vendor/gsap.min.js"></script>
<style>{css}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{len(order)}" data-width="1080" data-height="1920">
{chr(10).join(sheets)}
</div>
<script>
const tl = gsap.timeline({{ paused: true }});
window.__timelines = window.__timelines || {{}};
window.__timelines["main"] = tl;
</script></body></html>
"""
    (proj / "index.html").write_text(page, encoding="utf-8")
    return order


def render_pose_sheets(cfg: dict, bible: dict, pose_svgs: dict, out_dir: Path) -> dict[str, Path]:
    """pose_svgs: {char_id: {pose: (svg_text, (vbw, vbh), (gx, gy))}} -> {char_id: out_dir/poses_<id>.png}
    (one HyperFrames snapshot call for all characters)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    proj, snap = out_dir / "_poses_preview", out_dir / "_poses_snap"
    for d in (proj, snap):
        shutil.rmtree(d, ignore_errors=True)
    names = _build_pose_project(cfg, bible, pose_svgs, proj)
    frames = render.snapshot(cfg, proj, [i + 0.5 for i in range(len(names))], snap)
    if len(frames) != len(names):
        raise StageError(f"pose-sheet snapshot returned {len(frames)} frames, expected {len(names)}")
    result: dict[str, Path] = {}
    for name, src in zip(names, frames):
        dest = out_dir / f"poses_{name}.png"
        shutil.copy(src, dest)
        result[name] = dest
    shutil.rmtree(proj, ignore_errors=True)
    shutil.rmtree(snap, ignore_errors=True)
    return result


# ================================================================== design kit v2 helpers
_GROUPS_JS = """
const ITEMS = %ITEMS%;
const out = {};
document.querySelectorAll('svg[data-key]').forEach(svg => {
  const key = svg.getAttribute('data-key');
  const inv = (svg.getCTM() || new DOMMatrix()).inverse();
  const box = (el) => {
    const b = el.getBBox();
    const m = inv.multiply(el.getCTM());
    const pts = [[b.x, b.y], [b.x + b.width, b.y], [b.x, b.y + b.height], [b.x + b.width, b.y + b.height]]
      .map(([x, y]) => [m.a * x + m.c * y + m.e, m.b * x + m.d * y + m.f]);
    const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
    const x0 = Math.min(...xs), y0 = Math.min(...ys);
    return [x0, y0, Math.max(...xs) - x0, Math.max(...ys) - y0].map(v => Math.round(v * 100) / 100);
  };
  const r = {groups: {}};
  try {
    const b = svg.getBBox();
    r.bbox = [b.x, b.y, b.width, b.height].map(v => Math.round(v * 100) / 100);
    (ITEMS[key] || []).forEach(g => { const el = svg.querySelector('#' + key + '-' + g); r.groups[g] = el ? box(el) : null; });
  } catch (e) { r.error = String(e); }
  out[key] = r;
});
document.getElementById('out').textContent = JSON.stringify(out);
"""


def _read_pre(dom: str, what: str):
    a = dom.find('<pre id="out">')
    b = dom.find("</pre>", a) if a >= 0 else -1
    if a < 0 or b < 0:
        raise StageError(f"{what} page produced no output")
    raw = html.unescape(dom[a + len('<pre id="out">'):b]).strip()
    if not raw:
        raise StageError(f"{what} script did not run (empty output)")
    return json.loads(raw)


def measure_groups(cfg: dict, items: dict[str, tuple]) -> dict[str, dict]:
    """items: {key: (svg_text, (vb_w, vb_h), [group ids])} ->
    {key: {"bbox": [x, y, w, h], "groups": {gid: [x, y, w, h] | None}}} in viewBox units (generic: props, set angles)."""
    body = "\n".join(
        f'<div style="position:absolute;left:0;top:0">'
        f'{inline_svg(t, k, width=vb[0], height=vb[1], **{"data-key": k})}</div>'
        for k, (t, vb, _g) in items.items())
    js = _GROUPS_JS.replace("%ITEMS%", json.dumps({k: list(v[2]) for k, v in items.items()}))
    page = (f'<!doctype html><html><head><meta charset="utf-8"><style>body{{margin:0}}</style></head><body>'
            f'{body}<pre id="out"></pre><script>{js}</script></body></html>')
    with tempfile.TemporaryDirectory(prefix="reelgen-measure-") as d:
        f = Path(d) / "measure.html"
        f.write_text(page, encoding="utf-8")
        data = _read_pre(_run_chrome(cfg, f.resolve()), "measure")
    for k, r in data.items():
        if r.get("error"):
            raise StageError(f"measuring {k} failed: {r['error']}")
    return data


_CANVAS_JS = """
const JOBS = %JOBS%;
const load = (src) => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error('image failed to load')); i.src = src; });
const px = (img, w, h, bg) => { const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d', {willReadFrequently: true}); g.fillStyle = bg; g.fillRect(0, 0, w, h); g.drawImage(img, 0, 0, w, h); return g; };
(async () => {
  const out = {};
  for (const j of JOBS) {
    try {
      if (j.kind === 'diff') {
        const [a, b] = await Promise.all([load(j.a), load(j.b)]);
        const da = px(a, j.w, j.h, '#808080').getImageData(0, 0, j.w, j.h).data;
        const db = px(b, j.w, j.h, '#808080').getImageData(0, 0, j.w, j.h).data;
        let sum = 0, n = 0;
        for (let i = 0; i < da.length; i += 4) {
          let ma = 0, d = 0;
          for (let k = 0; k < 3; k++) { ma = Math.max(ma, Math.abs(da[i + k] - 128), Math.abs(db[i + k] - 128)); d += Math.abs(da[i + k] - db[i + k]); }
          if (ma > 6) { sum += d / 3; n++; }
        }
        out[j.key] = {diff: n ? sum / n / 255 : 0, mask_frac: n / (da.length / 4)};
      } else {
        const img = await load(j.a);
        const g = px(img, j.w, j.h, '#000000');
        const [x0, y0, x1, y1] = j.band;
        const d = g.getImageData(x0, y0, x1 - x0, y1 - y0).data;
        let s = 0, n = 0;
        for (let i = 0; i < d.length; i += 4) { s += 0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2]; n++; }
        out[j.key] = {luma: s / n / 255};
      }
    } catch (e) { out[j.key] = {error: String(e)}; }
  }
  document.getElementById('out').textContent = JSON.stringify(out);
})();
"""


def _data_url(svg: str, w: int, h: int) -> str:
    import base64
    t = inline_svg(svg, "px", width=w, height=h)
    return "data:image/svg+xml;base64," + base64.b64encode(t.encode("utf-8")).decode()


def _canvas_run(cfg: dict, jobs: list[dict]) -> dict:
    js = _CANVAS_JS.replace("%JOBS%", json.dumps(jobs))
    page = (f'<!doctype html><html><head><meta charset="utf-8"></head><body>'
            f'<pre id="out"></pre><script>{js}</script></body></html>')
    with tempfile.TemporaryDirectory(prefix="reelgen-canvas-") as d:
        f = Path(d) / "canvas.html"
        f.write_text(page, encoding="utf-8")
        data = _read_pre(_run_chrome(cfg, f.resolve(), budget=8000), "pixel-check")
    for k, r in data.items():
        if r.get("error"):
            raise StageError(f"pixel check {k} failed: {r['error']}")
    return data


def image_diff(cfg: dict, svg_a: str, svg_b: str, viewbox: tuple = (600, 900), k: float = 0.5) -> dict:
    """Render two SVGs on mid-grey at k x the viewBox size and compare. Returns {"diff": mean abs RGB difference
    (0..1) over the pixels either drawing touches, "mask_frac": share of the canvas those pixels cover}."""
    w, h = max(1, int(viewbox[0] * k)), max(1, int(viewbox[1] * k))
    return _canvas_run(cfg, [{"kind": "diff", "key": "d", "w": w, "h": h,
                              "a": _data_url(svg_a, w, h), "b": _data_url(svg_b, w, h)}])["d"]


def band_luma(cfg: dict, svg: str, viewbox: tuple, band: tuple, k: float = 0.5) -> float:
    """Mean luma (0..1) of the viewBox rectangle `band` = (x0, y0, x1, y1), rendered at k x on black."""
    w, h = max(1, int(viewbox[0] * k)), max(1, int(viewbox[1] * k))
    b = [int(round(v * k)) for v in band]
    return _canvas_run(cfg, [{"kind": "band", "key": "b", "w": w, "h": h, "a": _data_url(svg, w, h), "band": b}])["b"]["luma"]


def render_html_sheets(cfg: dict, bible: dict, sheets: dict[str, str], out_dir: Path, extra_css: str = "",
                       fonts: list[Path] | None = None) -> dict[str, Path]:
    """sheets: {name: inner HTML (absolutely positioned in a 1080x1920 .sheet)} -> {name: out_dir/<name>.png},
    all in one HyperFrames snapshot call. The standard sheet CSS (.title .sub .lbl .floor .vig, caption font) applies.
    `fonts`: extra font files copied to assets/fonts/ (the caller's extra_css declares their @font-face)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    proj, snap = out_dir / "_sheets_project", out_dir / "_sheets_snap"
    for d in (proj, snap):
        shutil.rmtree(d, ignore_errors=True)
    (proj / "assets/vendor").mkdir(parents=True, exist_ok=True)
    (proj / "assets/fonts").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "assets/vendor/gsap.min.js", proj / "assets/vendor/gsap.min.js")
    font = ROOT / cfg["fonts"]["caption_roman"]
    shutil.copy(font, proj / "assets/fonts" / font.name)
    for extra in fonts or []:
        shutil.copy(extra, proj / "assets/fonts" / Path(extra).name)
    ground = (bible.get("style") or {}).get("ground") or "#120b07"
    names = list(sheets)
    body = "\n".join(
        f'<div class="sheet clip" data-start="{i}" data-duration="1" data-track-index="0">{sheets[n]}</div>'
        for i, n in enumerate(names))
    css = _CSS.replace("%FONT%", font.name).replace("%GROUND%", ground) + extra_css
    page = f"""<!doctype html>
<html><head><meta charset="UTF-8" /><meta name="viewport" content="width=1080, height=1920" />
<title>ReelGen review sheets</title>
<script src="assets/vendor/gsap.min.js"></script>
<style>{css}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{len(names)}" data-width="1080" data-height="1920">
{body}
</div>
<script>
const tl = gsap.timeline({{ paused: true }});
window.__timelines = window.__timelines || {{}};
window.__timelines["main"] = tl;
</script></body></html>
"""
    (proj / "index.html").write_text(page, encoding="utf-8")
    frames = render.snapshot(cfg, proj, [i + 0.5 for i in range(len(names))], snap)
    if len(frames) != len(names):
        raise StageError(f"sheet snapshot returned {len(frames)} frames, expected {len(names)}")
    result: dict[str, Path] = {}
    for n, src in zip(names, frames):
        dest = out_dir / f"{n}.png"
        shutil.copy(src, dest)
        result[n] = dest
    shutil.rmtree(proj, ignore_errors=True)
    shutil.rmtree(snap, ignore_errors=True)
    return result
