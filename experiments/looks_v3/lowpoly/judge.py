"""Ask Jev image which of two iterations is closer to the reference, in both orders (so position bias shows).

    .venv/bin/python experiments/looks_v3/lowpoly/judge.py 1:7 3:7 1:4      # writes judge.json
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from jev import IMG, ask, choice  # noqa: E402

Q = ("`reference` is a screenshot of a low-poly 3D night campfire scene (ignore the phone app icons and the text on "
     "it). `a` and `b` are two attempts to rebuild it. Which attempt is closer to `reference` overall: character "
     "design and proportions, colours, lighting and composition?")


def one(first: str, second: str) -> dict:
    r = ask({"reference": IMG(HERE / "ref_916.png", 1024), "a": IMG(HERE / first, 1024), "b": IMG(HERE / second, 1024)},
            {"closer": choice(Q, {"a": "attempt `a` is closer to `reference`", "b": "attempt `b` is closer to `reference`"})})
    return r["answers"]["closer"] if "answers" in r else r


if __name__ == "__main__":
    out = []
    for pair in sys.argv[1:]:
        early, late = (f"iter_{n}.png" for n in pair.split(":"))
        ab, ba = one(early, late), one(late, early)
        out.append({"early": early, "late": late, "early_shown_first": ab, "late_shown_first": ba})
        print(json.dumps(out[-1]))
    (HERE / "judge.json").write_text(json.dumps(out, indent=2))
