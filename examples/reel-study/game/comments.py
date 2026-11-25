"""A YouTube Short's top comments, sorted by why people wrote them.

    fetch(url)                -> (comments, info)    yt-dlp, top-level comments only, no author names kept
    sort(comments, title)     -> why per comment, a short summary, what viewers ask for (one Claude call)
    make(url, dest)           -> fetch + sort + write the COMMENTS file
    for_reel(url, dest, ...)  -> the same, or a copy of a file fetched earlier

    python comments.py fetch <url> --out <file> [--force]     (status in <file>.status.json while it runs)
    python comments.py show <file>
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import claude_call  # noqa: E402
import fetch as fetch_mod  # noqa: E402

WHY = ["own_story", "theory_or_question", "where_from", "tag_or_send", "correction", "part_2", "praise", "other"]
WHY_LABELS = {"own_story": "Their own story", "theory_or_question": "A theory or a question",
              "where_from": "Where they're from", "tag_or_send": "Tagging or sending to a friend",
              "correction": "A correction", "part_2": "Asking for a part 2", "praise": "Praise", "other": "Other"}
MODEL = "claude-sonnet-5-5"
CALL = claude_call.ask  # tests replace it: CALL(blocks, schema, model=...) -> {"data", "seconds", "model", "cost_usd"}
MAX = 100


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def fetch(url: str, n: int = MAX) -> tuple[list[dict], dict]:
    """The top n top-level comments (most liked first) and a few details of the video."""
    args = fetch_mod.youtube_args() + ["--skip-download", "--write-comments", "--extractor-args",
                                       f"youtube:comment_sort=top;max_comments={n},{n},0,0", "-J", url]
    try:
        p = fetch_mod.run_ytdlp(args, timeout=600)
    except Exception as exc:  # noqa: BLE001
        if exc.__class__.__name__ == "TimeoutExpired":
            raise fetch_mod.FetchError("reading the comments took too long; try again") from exc
        if isinstance(exc, FileNotFoundError):
            raise fetch_mod.FetchError("yt-dlp is not installed") from exc
        raise
    if p.returncode != 0:
        raise fetch_mod.FetchError(fetch_mod._youtube_error(p.stderr or ""))
    try:
        data = json.loads(p.stdout)
    except ValueError as exc:
        raise fetch_mod.FetchError("yt-dlp gave no readable details for this link") from exc
    out = []
    for c in (data.get("comments") or []) if isinstance(data, dict) else []:
        if not isinstance(c, dict) or c.get("parent") not in (None, "root"):
            continue
        text = str(c.get("text") or "").strip()[:1000]
        if not text:
            continue
        likes = c.get("like_count")
        out.append({"id": str(c.get("id") or f"c{len(out) + 1}"), "text": text,
                    "likes": int(likes) if isinstance(likes, (int, float)) and not isinstance(likes, bool) else None,
                    "pinned": bool(c.get("is_pinned")), "by_creator": bool(c.get("author_is_uploader"))})
    out.sort(key=lambda c: -(c["likes"] or 0))
    vid = data.get("id") if isinstance(data, dict) else None
    info = {"title": (data.get("title") if isinstance(data, dict) else "") or "",
            "views": fetch_mod._int(data.get("view_count")) if isinstance(data, dict) else None,
            "url": fetch_mod.youtube_url(vid) if vid else url,
            "comment_count": fetch_mod._int(data.get("comment_count")) if isinstance(data, dict) else None}
    return out[:n], info


def _schema() -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["comments", "summary", "asks"],
            "properties": {
                "comments": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False, "required": ["i", "why"],
                    "properties": {"i": {"type": "integer"}, "why": {"type": "string", "enum": WHY}}}},
                "summary": {"type": "string"},
                "asks": {"type": "array", "maxItems": 5, "items": {"type": "string"}}}}


BRIEF = """These are the top comments under a short video titled "{title}". For each comment, say the main reason the \
person wrote it. Pick one, the main one:
- own_story: tells their own experience, or a story like it
- theory_or_question: a theory about what happened, an explanation, or a question about it
- where_from: says where they are from or names their place
- tag_or_send: tags someone with @ or says they are sending or showing it to someone
- correction: corrects a fact or points out a mistake
- part_2: asks for a part 2, the next episode or more
- praise: compliments the video, the voice, the animation (emoji-only cheering counts)
- other: jokes, spam, anything else

Then write a "summary" of 2-3 plain sentences: why people commented, and what that says about what made them write. \
And up to 5 "asks": what viewers ask for, in a few words each.

Comments, as [number] (likes) text:
"""


def sort(comments: list[dict], title: str = "", call=None) -> dict:
    """One Claude call -> {"why": {comment id: why}, "summary", "asks", "model", "cost_usd"}."""
    if not comments:
        return {"why": {}, "summary": "No comments were read.", "asks": [], "model": None, "cost_usd": 0.0}
    lines = []
    for i, c in enumerate(comments, 1):
        text = " ".join(c["text"].split())[:300]
        lines.append(f"[{i}] ({c.get('likes') or 0}) {text}")
    blocks = [{"type": "text", "text": BRIEF.format(title=title or "(untitled)") + "\n".join(lines)}]
    res = (call or CALL)(blocks, _schema(), model=MODEL)
    data = res.get("data") or {}
    why = {c["id"]: "other" for c in comments}
    for row in data.get("comments") or []:
        i, w = row.get("i") if isinstance(row, dict) else None, row.get("why") if isinstance(row, dict) else None
        if isinstance(i, int) and not isinstance(i, bool) and 1 <= i <= len(comments) and w in WHY:
            why[comments[i - 1]["id"]] = w
    asks = [str(a).strip() for a in (data.get("asks") or []) if str(a).strip()][:5]
    return {"why": why, "summary": str(data.get("summary") or "").strip(), "asks": asks,
            "model": res.get("model") or MODEL, "cost_usd": res.get("cost_usd") or 0.0}


def build(source: dict, comments: list[dict], sorted_: dict, fetched_at: str) -> dict:
    """The COMMENTS file."""
    why = sorted_.get("why") or {}
    rows = [{**c, "why": why.get(c["id"], "other")} for c in comments]
    counts = {w: sum(1 for r in rows if r["why"] == w) for w in WHY}
    total = len(rows)
    share = {w: round(counts[w] / total, 2) if total else 0.0 for w in WHY}
    top = {w: [r["id"] for r in sorted((r for r in rows if r["why"] == w), key=lambda r: -(r["likes"] or 0))[:3]]
           for w in WHY}
    return {"version": 1, "source": source, "fetched_at": fetched_at, "sorted_at": _now(),
            "model": sorted_.get("model"), "cost_usd": sorted_.get("cost_usd") or 0.0, "count": total,
            "why_counts": counts, "why_share": share, "summary": sorted_.get("summary") or "",
            "asks": sorted_.get("asks") or [], "top": top, "comments": rows}


def _write(dest: Path, data: dict) -> None:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, dest)


def make(url: str, dest: Path, force: bool = False, log=print) -> dict:
    """Fetch, sort and write the COMMENTS file (an existing one is kept unless `force`)."""
    dest = Path(dest)
    if dest.is_file() and not force:
        return json.loads(dest.read_text(encoding="utf-8"))
    log("Reading the comments")
    got, info = fetch(url)
    fetched = _now()
    log(f"Sorting {len(got)} comments by why they were written")
    res = sort(got, info.get("title") or "")
    data = build({"platform": "youtube", "url": info.get("url") or url, "title": info.get("title") or "",
                  "views": info.get("views")}, got, res, fetched)
    _write(dest, data)
    return data


def for_reel(url: str, dest: Path, prefetched=None, log=print) -> dict | None:
    """The reel's comments file: a copy of `prefetched` when it is a file, else made now."""
    dest = Path(dest)
    if dest.is_file():
        return json.loads(dest.read_text(encoding="utf-8"))
    if prefetched and Path(prefetched).is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(prefetched, dest)
        log("Comments copied from the finder")
        return json.loads(dest.read_text(encoding="utf-8"))
    return make(url, dest, log=log)


def _status(out: Path, state: str, error: str | None = None) -> Path:
    p = out.with_name(out.name + ".status.json")
    p.write_text(json.dumps({"state": state, "pid": os.getpid(), "error": error, "at": _now()}), encoding="utf-8")
    return p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="comments.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("url")
    f.add_argument("--out", required=True)
    f.add_argument("--force", action="store_true")
    s = sub.add_parser("show")
    s.add_argument("file")
    a = ap.parse_args(argv)
    if a.cmd == "show":
        d = json.loads(Path(a.file).read_text(encoding="utf-8"))
        print(f"{d.get('count')} comments: " + ", ".join(f"{w} {n}" for w, n in (d.get("why_counts") or {}).items()))
        print(d.get("summary") or "")
        return 0
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    status = _status(out, "fetching")
    try:
        make(a.url, out, force=a.force)
    except Exception as exc:  # noqa: BLE001
        _status(out, "failed", str(exc))
        print(f"failed: {exc}", file=sys.stderr)
        return 1
    status.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
