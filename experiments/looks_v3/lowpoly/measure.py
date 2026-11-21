"""Side-by-side sheet and measured differences against the 9:16 crop of the reference (ref_916.png).

    .venv/bin/python experiments/looks_v3/lowpoly/measure.py final.png        # writes cmp_final.png, prints numbers
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from reelgen.studio import look_measure as lm  # noqa: E402

REF = HERE / "ref_916.png"
# the phone app's interface in the 1080 x 1920 crop: status row, search, caption, the icon column, the author row
OVERLAYS = [[0, 0, 1080, 150], [150, 250, 640, 350], [930, 1010, 1080, 1920], [0, 1790, 760, 1920]]
PALETTE = ["#08102b", "#0f183a", "#1d244e", "#433b59", "#1f0e0c", "#4b2314", "#7c3a20", "#c66432", "#e4a666",
           "#705463", "#a5786e", "#2a32a0"]


def measure(name: str) -> dict:
    ours = HERE / name
    lm.compare_image(REF, ours, HERE / f"cmp_{ours.stem}.png")
    diff = lm.diff_map(REF, ours, OVERLAYS, HERE / f"diff_{ours.stem}.png")
    masses = lm.colour_masses(REF, ours, PALETTE, OVERLAYS)
    return {"mean": diff["mean"], "hot": diff["hot"], "masses": masses, "text": lm.measured_text(diff, masses)}


if __name__ == "__main__":
    for n in sys.argv[1:]:
        m = measure(n)
        print(f"{n}: mean difference {m['mean']:.4f}")
        print(m["text"])
