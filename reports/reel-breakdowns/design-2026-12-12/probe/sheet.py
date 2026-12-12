import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, "/Users/saurabhdabral/Desktop/remotion.nosync")
from reelgen.looktrace.render import svg_to_png

HERE = Path(__file__).resolve().parent
OUT, REF = HERE / "out", HERE / "ref"
for n in ("probe_place", "probe_character", "probe_monster"):
    svg = OUT / f"{n}.svg"
    if svg.exists():
        bg = "transparent" if n == "probe_character" else "#000"
        svg_to_png(svg, OUT / f"{n}.png", 1080, 1920, background=bg, timeout=180)

place = Image.open(OUT / "probe_place.png").convert("RGBA")
char = Image.open(OUT / "probe_character.png").convert("RGBA")
s = 0.75
c2 = char.resize((int(1080 * s), int(1920 * s)), Image.LANCZOS)
comp = place.copy()
comp.alpha_composite(c2, (int(540 - 540 * s), int(1790 - 1820 * s)))
comp.convert("RGB").save(OUT / "probe_place_with_hukma.png")

rows = [
    ("PROBE: our pipeline, richer style", [(OUT / "probe_place.png", "Kuldhara lane (place)"),
                                           (OUT / "probe_place_with_hukma.png", "Hukma in the lane"),
                                           (OUT / "probe_monster.png", "Chudail close-up")]),
    ("WINNER: Nirnaam, 14.7M views", [(REF / "win_lane.png", "lane at night (6 s)"),
                                      (REF / "win_person.png", "person in a place (0 s)"),
                                      (REF / "win_monster.png", "chudail close-up (10 s)")]),
    ("OURS TODAY", [(REF / "ours_lane.png", "Kuldhara lanes, wide (24 s)"),
                    (REF / "ours_person.png", "Kuldhara, Hukma (0 s)"),
                    (REF / "ours_monster.png", "Gaon street light ghost (0 s)")]),
]
CW, CH, LW, TH = 432, 768, 250, 44
sheet = Image.new("RGB", (LW + 3 * CW + 4 * 10, len(rows) * (CH + TH + 20) + 10), "white")
d = ImageDraw.Draw(sheet)
try:
    font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 22)
    big = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 26)
except OSError:
    font = big = ImageFont.load_default()
y = 10
for label, cells in rows:
    words, line, lines = label.split(), "", []
    for w in words:
        if d.textlength(line + " " + w, font=big) > LW - 20 and line:
            lines.append(line); line = w
        else:
            line = (line + " " + w).strip()
    lines.append(line)
    for i, l in enumerate(lines):
        d.text((10, y + CH // 2 - 20 + i * 32), l, fill="black", font=big)
    x = LW
    for path, cap in cells:
        im = Image.open(path).convert("RGB").resize((CW, CH), Image.LANCZOS)
        sheet.paste(im, (x, y))
        d.text((x + 4, y + CH + 8), cap, fill="black", font=font)
        x += CW + 10
    y += CH + TH + 20
dest = Path("/Users/saurabhdabral/Desktop/remotion.nosync/reports/reel-breakdowns/design-2026-12-12/probe-richer-style.jpg")
sheet.save(dest, quality=88)
print(dest)
