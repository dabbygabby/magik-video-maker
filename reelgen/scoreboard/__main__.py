"""`python -m reelgen.scoreboard <command>`: backfill, read a recording, import YouTube, show a board, set the bar."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from reelgen.config import load_config, load_env


def _n(v: Any, fmt: str = "{}") -> str:
    return "-" if v is None else fmt.format(v)


def cmd_backfill(_: argparse.Namespace) -> None:
    from reelgen.scoreboard import backfill
    print(json.dumps(backfill.backfill(step=print), indent=1, default=str))


def cmd_read(a: argparse.Namespace) -> None:
    from reelgen.scoreboard import instagram
    read = instagram.read_recording(Path(a.file).expanduser(), a.channel, load_config(), print)
    print(f"\nRead {read['id']} ({read['channel']}): {len(read['reels'])} reels")
    for r in read["reels"]:
        failed = sum(1 for c in r.get("checks") or [] if not c.get("ok"))
        print(f"  {r['key']}  post={_n(r.get('post'))}  cover={_n(r.get('cover'))!r}  views={_n(r.get('views'))}  "
              f"viewers={_n(r.get('viewers'))}  shares={_n(r.get('shares'))}  comments={_n(r.get('comments'))}  "
              f"checks failed={failed}")


def cmd_youtube_import(a: argparse.Namespace) -> None:
    from reelgen.scoreboard import youtube
    text = sys.stdin.read() if a.file == "-" else Path(a.file).expanduser().read_text(encoding="utf-8")
    print(json.dumps(youtube.record_import(json.loads(text))))


def cmd_show(a: argparse.Namespace) -> None:
    from reelgen.scoreboard import board as board_mod
    b = board_mod.board(a.channel)
    for p in b["posts"]:
        ig, yt = p.get("ig") or {}, p.get("yt") or {}
        k = ig.get("per_1k") or {}
        print(f"{p['id']:<28} viewers={_n(ig.get('viewers'))} skip={_n(ig.get('skip_pct'))} "
              f"sends/1k={_n(k.get('sends'))} comments/1k={_n(k.get('comments'))} saves/1k={_n(k.get('saves'))} "
              f"yt views={_n(yt.get('views'))} stayed={_n(yt.get('stayed_pct'))}")
    print()
    for f in b["formats"]:
        v = " ".join(f"{k}={x['state']}" for k, x in f["verdicts"].items())
        print(f"{f['label']:<24} reels={f['reels']} viewers={f['viewers']}  {v}")


def cmd_snippet(a: argparse.Namespace) -> None:
    from reelgen.scoreboard import youtube
    print(youtube.snippet(a.origin))


def cmd_set_bar(a: argparse.Namespace) -> None:
    from reelgen.scoreboard import board as board_mod
    bar = board_mod.set_bar(a.channel, a.test_started)["bar"]
    print(json.dumps(bar, indent=1))


def main(argv: list[str] | None = None) -> None:
    load_env()
    ap = argparse.ArgumentParser(prog="python -m reelgen.scoreboard")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("backfill").set_defaults(fn=cmd_backfill)
    p = sub.add_parser("read")
    p.add_argument("file")
    p.add_argument("--channel")
    p.set_defaults(fn=cmd_read)
    p = sub.add_parser("youtube-import")
    p.add_argument("file", help="a JSON file, or - for stdin")
    p.set_defaults(fn=cmd_youtube_import)
    p = sub.add_parser("show")
    p.add_argument("channel")
    p.set_defaults(fn=cmd_show)
    p = sub.add_parser("snippet")
    p.add_argument("--origin", default="http://localhost:4100")
    p.set_defaults(fn=cmd_snippet)
    p = sub.add_parser("set-bar")
    p.add_argument("channel")
    p.add_argument("--test-started")
    p.set_defaults(fn=cmd_set_bar)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
