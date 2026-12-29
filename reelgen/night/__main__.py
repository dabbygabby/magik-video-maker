"""python -m reelgen.night run --channel <cid> [--label L] [--count N] [--look L] [--ideas-only]
                        one --channel <cid> --date YYYY-MM-DD --sid <story>     (one reel; the run starts these)
                        cleanup | trash | picks | report --channel <cid>       (reelgen/night/housekeeping.py)"""
from __future__ import annotations

import argparse
import sys

from reelgen.night import housekeeping


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("cleanup", "trash", "picks", "report"):
        housekeeping.main(argv)
        return
    p = argparse.ArgumentParser(prog="python -m reelgen.night")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="tonight's reels for a channel")
    r.add_argument("--channel", required=True)
    r.add_argument("--label", help="the Desktop folder's name (default: the date)")
    r.add_argument("--count", type=int)
    r.add_argument("--look")
    r.add_argument("--ideas-only", action="store_true")
    o = sub.add_parser("one", help="one night story, idea to judged reel")
    o.add_argument("--channel", required=True)
    o.add_argument("--date", required=True)
    o.add_argument("--sid", required=True)
    a = p.parse_args(argv)
    from reelgen.night import run
    if a.cmd == "run":
        print(run.run_night(a.channel, label=a.label, count=a.count, look=a.look, ideas_only=a.ideas_only))
    else:
        run.one(a.channel, a.date, a.sid)


if __name__ == "__main__":
    main()
