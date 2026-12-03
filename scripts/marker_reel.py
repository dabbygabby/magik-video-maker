#!/usr/bin/env python3
"""marker_reel.py: build, check, snapshot and render marker-on-lined-paper physics reels from the marker-kit.

  python3 scripts/marker_reel.py new <folder>               starter scenes.js (never overwrites)
  python3 scripts/marker_reel.py alpha <folder> <topic>     Alpha Physics starter script.json (docs/alpha-reels.md)
  python3 scripts/marker_reel.py build <folder>             writes <folder>/composition/index.html
  python3 scripts/marker_reel.py check <folder>             HyperFrames check (lint + runtime + layout)
  python3 scripts/marker_reel.py snap <folder> [times...]   stills + contact sheet in <folder>/snap/
  python3 scripts/marker_reel.py render <folder>            -> <folder>/<name>.mp4
  python3 scripts/marker_reel.py final <folder>             remux <folder>/mix.wav -> <folder>/<name>-sound.mp4

<folder> holds lines.json, words.json, audio.wav, scenes.js (and optionally shots.md, cues.json, mix.wav).
Python 3.11, stdlib only; needs node, ffmpeg and the HyperFrames skill launcher in .claude/skills/hyperframes.
See docs/marker-kit.md.
"""
import json, os, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "assets" / "marker-kit"
CLI = ROOT / ".claude/skills/hyperframes/scripts/plugin-cli.mjs"
CLI_VERSION = "0.9.65"
ENV = dict(os.environ, HYPERFRAMES_NO_TELEMETRY="1")


def die(msg):
    print("error: " + msg, file=sys.stderr)
    sys.exit(1)


def folder_arg(args):
    if not args:
        die("give the reel folder, e.g. work/torque-kit")
    f = Path(args[0]).resolve()
    if not f.is_dir():
        die(f"{f} is not a folder (run `new` first)")
    return f


def name_of(folder):
    return folder.name


def read_json(p):
    try:
        return json.loads(Path(p).read_text())
    except FileNotFoundError:
        die(f"missing {p}")


def hf(cmd, args, cwd):
    full = ["node", str(CLI), "--cli-version", CLI_VERSION, cmd] + args
    return subprocess.run(full, cwd=cwd, env=ENV).returncode


def find_asset_source():
    """An existing reel whose composition/assets has gsap + fonts."""
    cands = sorted((ROOT / "work").glob("*/composition/assets"))
    cands.sort(key=lambda p: (p.parent.parent.name != "torque-reel", p.parent.parent.name))
    for c in cands:
        if (c / "gsap.min.js").exists() and (c / "fonts" / "Caveat.ttf").exists() and (c / "fonts" / "Poppins-ExtraBold.ttf").exists():
            return c
    die("no reel with assets/gsap.min.js + fonts/Caveat.ttf + fonts/Poppins-ExtraBold.ttf found under work/*/composition/assets")


# ---------------------------------------------------------------- new
STARTER = """// scenes.js for {name}: only this reel's drawings and timing. The kit (assets/marker-kit/kit.js) gives you
// tl, stage, WORDS, LINES, DUR, colours (INK RED BLUE PAPER PENCIL), wt(key,word) and the helpers below.
// Rules: draw 0.25-0.4 s BEFORE the word is said; red = forces/results, blue = lengths/geometry;
// drawings live between y=260 and y=1420 (SAFE.drawTop / SAFE.drawBot), captions own y~1540, nothing half off-frame.

// line ids from lines.json, under short keys
const LN = {ln};

// the hook card over the first line: *red* ~blue~ markup
hookCard('Sirf *10 N* se kholo', 0, LE(LN.A));

// a scene = a full page visible over [a,b); each scene is a drawing on lined paper
{{ const a=LS(LN.A), b=LS(LN.B)||DUR, p=scene(a,b); drift(p,a,b,1.05);
  // a marker line, drawn on from a+0.2 s over 0.4 s
  const floor=P(p,lineD([120,1200],[960,1200],2.5,120),{{sw:12}}); draw(floor,a+0.2,0.4);
  // a red force arrow, a blue length marker and a label written by the marker
  const f=P(p,arrowD([540,1180],[540,780],36),{{stroke:RED,sw:14}}); draw(f,a+0.5,0.35);
  dimLine(p,120,540,1290,a+0.9);
  const l=lab(p,{{text:'F = 10 N',x:700,y:960,size:110,color:RED,align:'center',w:420}}); write(l,a+0.6,0.4);
  // a formula: real root over a whole fraction, superscripts
  const eq=formula(p,{{x:540,y:560,size:120,tex:'\\\\tau = F \\\\times d_\\\\perp',color:RED}}); writeF(eq,a+1.0,0.8);
  const ke=formula(p,{{x:540,y:380,size:100,tex:'v = \\\\sqrt{{\\\\frac{{2 g h}}{{1 + k}}}}',color:BLUE}}); writeF(ke,a+1.6,0.8);
}}

// cards built from data: pops over its line / holds to the end
sendCard(LN.B);
endCard('KEYWORD', 'what they get in the DM', LN.{last});
// captions are built from WORDS automatically at the end
"""


def cmd_new(args):
    if not args:
        die("give the reel folder")
    f = Path(args[0]).resolve()
    f.mkdir(parents=True, exist_ok=True)
    s = f / "scenes.js"
    if s.exists():
        die(f"{s} exists, not overwriting")
    keys = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    lines = []
    lp = f / "lines.json"
    if lp.exists():
        lines = [x["id"] for x in read_json(lp)["lines"]]
    ln = {}
    for i, lid in enumerate(lines):
        k = keys[i] if i < len(keys) else keys[i // 26 - 1] + keys[i % 26]
        ln[k] = lid
    if not ln:
        ln = {"A": "p1s1_0_hook", "B": "p1s1_1_line"}
    last = list(ln)[-1]
    ln_js = "{" + ",".join(f"{k}:'{v}'" for k, v in ln.items()) + "}"
    s.write_text(STARTER.format(name=f.name, ln=ln_js, last=last))
    print(f"wrote {s}\nnext: put lines.json, words.json and audio.wav in {f}, then `build`")


def cmd_alpha(args):
    """Alpha Physics: a starter script.json (the problem-first shape, docs/alpha-reels.md) with the topic filled in."""
    if len(args) < 2:
        die('give the reel folder and the topic, e.g. alpha work/projectile-2 "Projectile"')
    f = Path(args[0]).resolve()
    f.mkdir(parents=True, exist_ok=True)
    out = f / "script.json"
    if out.exists():
        die(f"{out} exists, not overwriting")
    out.write_text((KIT / "alpha-script.json").read_text().replace("<Topic as on the card, e.g. Projectile>", args[1]).replace("<Topic>", args[1]))
    print(f"wrote {out}\nnext: fill every <...> (docs/alpha-reels.md), voice it, then `new` for scenes.js and end on sheetCard")


# ---------------------------------------------------------------- build
def js_json(x):
    return json.dumps(x, ensure_ascii=False).replace("</", "<\\/")


def cmd_build(args):
    f = folder_arg(args)
    lines = read_json(f / "lines.json")
    words = read_json(f / "words.json")
    scenes = f / "scenes.js"
    if not scenes.exists():
        die(f"missing {scenes} (run `new`)")
    audio = f / "audio.wav"
    if not audio.exists():
        die(f"missing {audio}")
    dur = lines.get("duration")
    if dur is None:
        dur = max(x["end"] for x in lines["lines"])
    comp = f / "composition"
    assets = comp / "assets"
    (assets / "fonts").mkdir(parents=True, exist_ok=True)
    src = find_asset_source()
    shutil.copy2(src / "gsap.min.js", assets / "gsap.min.js")
    for font in ("Caveat.ttf", "Poppins-ExtraBold.ttf"):
        shutil.copy2(src / "fonts" / font, assets / "fonts" / font)
    shutil.copy2(audio, assets / "audio.wav")
    tpl = (KIT / "template.html").read_text()
    seed = 20261130
    repl = {
        "{{TITLE}}": name_of(f),
        "{{KITCSS}}": (KIT / "kit.css").read_text(),
        "{{DUR}}": repr(float(dur)) if dur != int(dur) else str(int(dur)),
        "{{WORDS}}": js_json(words["words"]),
        "{{LINES}}": js_json(lines["lines"]),
        "{{SEED}}": str(seed),
        "{{KITJS}}": (KIT / "kit.js").read_text(),
        "{{SCENES}}": scenes.read_text(),
    }
    # replace data placeholders first, code placeholders last (code may contain "{{")
    order = ["{{TITLE}}", "{{KITCSS}}", "{{DUR}}", "{{WORDS}}", "{{LINES}}", "{{SEED}}", "{{KITJS}}", "{{SCENES}}"]
    out = tpl
    for k in order:
        out = out.replace(k, repl[k]) if k not in ("{{KITJS}}", "{{SCENES}}") else out
    out = out.replace("{{KITJS}}", repl["{{KITJS}}"]).replace("{{SCENES}}", repl["{{SCENES}}"])
    (comp / "index.html").write_text(out)
    print(f"built {comp / 'index.html'}  ({len(out)/1024:.1f} KB, {dur}s, {len(words['words'])} words)")


# ---------------------------------------------------------------- check / snap / render / final
def cmd_check(args):
    f = folder_arg(args)
    sys.exit(hf("check", ["."], f / "composition"))


def cmd_snap(args):
    f = folder_arg(args)
    times = [float(t) for t in args[1:]]
    if not times:
        dur = read_json(f / "lines.json").get("duration") or 60
        n = 12
        times = [round((i + 0.5) * dur / n, 2) for i in range(n)]
    out = f / "snap"
    out.mkdir(exist_ok=True)
    for old in out.glob("at-*.png"):
        old.unlink()
    rc = hf("snapshot", [".", "--at", ",".join(str(t) for t in times), "--no-end", "--keep", "--output", str(out)], f / "composition")
    if rc:
        sys.exit(rc)
    pngs = [out / f"at-{t:g}s.png" for t in times]
    pngs = [p for p in pngs if p.exists()]
    if not pngs:
        die("no snapshots written")
    cols = min(6, len(pngs))
    rows = (len(pngs) + cols - 1) // cols
    inputs, filt, lay = [], [], []
    for i, p in enumerate(pngs):
        inputs += ["-i", str(p)]
        filt.append(f"[{i}:v]scale=270:480[s{i}]")
        lay.append(f"{(i % cols) * 270}_{(i // cols) * 480}")
    chain = ";".join(filt) + ";" + "".join(f"[s{i}]" for i in range(len(pngs))) + f"xstack=inputs={len(pngs)}:layout={'|'.join(lay)}:fill=white[o]"
    sheet = out / "contact-sheet.jpg"
    if len(pngs) == 1:
        shutil.copy2(pngs[0], sheet)
    else:
        subprocess.run(["ffmpeg", "-y", "-v", "error"] + inputs + ["-filter_complex", chain, "-map", "[o]", "-frames:v", "1", "-q:v", "3", str(sheet)], check=True)
    print(f"{len(pngs)} stills in {out}; contact sheet {sheet}")


def cmd_render(args):
    f = folder_arg(args)
    outp = f / f"{name_of(f)}.mp4"
    rc = hf("render", [".", "-o", str(outp), "--fps", "30", "--quiet"], f / "composition")
    if rc:
        sys.exit(rc)
    print(f"rendered {outp}")


def cmd_final(args):
    f = folder_arg(args)
    mix = f / "mix.wav"
    base = f / f"{name_of(f)}.mp4"
    if not mix.exists():
        die(f"no {mix}: nothing to remux (the silent-picture render is {base})")
    if not base.exists():
        die(f"render first: {base} is missing")
    outp = f / f"{name_of(f)}-sound.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(base), "-i", str(mix), "-map", "0:v:0", "-map", "1:a:0",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(outp)], check=True)
    print(f"wrote {outp}")


COMMANDS = {"new": cmd_new, "alpha": cmd_alpha, "build": cmd_build, "check": cmd_check, "snap": cmd_snap, "render": cmd_render, "final": cmd_final}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(2)
    COMMANDS[sys.argv[1]](sys.argv[2:])
