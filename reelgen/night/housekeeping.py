"""Nightly housekeeping: free disk, trash old Desktop copies, find which reel was posted, report."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from reelgen import config as _config

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _root(root: Path | None) -> Path:
    return Path(root) if root is not None else Path(_config.ROOT)


def _now(now: datetime | None) -> datetime:
    return now or datetime.now()


def _read(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def _parse(s: Any) -> datetime | None:
    if not s or not isinstance(s, str):
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _settings(cid: str, root: Path) -> dict:
    s = _read(root / "library" / "night" / cid / "settings.json", {}) or {}
    return {
        "deliver_dir": s.get("deliver_dir") or f"~/Desktop/Reels/{cid}",
        "keep_heavy_hours": s.get("keep_heavy_hours", 24),
        "keep_desktop_days": s.get("keep_desktop_days", 7),
    }


def nights(cid: str, root: Path | None = None) -> list[tuple[str, Path, dict]]:
    """Every night.json of a channel as (date, path, data), oldest first."""
    base = _root(root) / "library" / "night" / cid
    out: list[tuple[str, Path, dict]] = []
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir()):
        if not d.is_dir() or not _DATE_RE.match(d.name):
            continue
        data = _read(d / "night.json")
        if isinstance(data, dict):
            out.append((d.name, d / "night.json", data))
    return out


def _size(p: Path) -> int:
    if p.is_file():
        try:
            return p.stat().st_size
        except OSError:
            return 0
    total = 0
    for f in p.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


def _heavy(folder: Path, sid: str) -> list[Path]:
    found: list[Path] = []
    if not folder.is_dir():
        return found
    for name in ("line_check", "night_frames", "qa"):
        p = folder / name
        if p.is_dir():
            found.append(p)
    for p in folder.rglob("renders"):
        if p.is_dir() and not any(q in p.parents for q in found):
            found.append(p)
    keep = f"{sid}-p1.mp4"
    for p in folder.glob("*.mp4"):
        if p.is_file() and p.name != keep:
            found.append(p)
    return found


def cleanup(cid: str, root: Path | None = None, now: datetime | None = None, dry: bool = False) -> dict:
    """Delete heavy regenerable files of finished stories older than keep_heavy_hours."""
    r, n = _root(root), _now(now)
    cfg = _settings(cid, r)
    cutoff = timedelta(hours=float(cfg["keep_heavy_hours"]))
    result: list[dict] = []
    total = 0
    for _date, path, data in nights(cid, r):
        changed = False
        for st in data.get("stories") or []:
            if st.get("status") == "running" or st.get("cleaned_at"):
                continue
            fin = _parse(st.get("finished_at")) or _parse(data.get("finished_at"))
            if fin is None or n - fin < cutoff:
                continue
            sid = st.get("sid") or ""
            folder = r / "work" / f"{sid}-p1"
            items = _heavy(folder, sid)
            freed = sum(_size(p) for p in items)
            removed = [str(p.relative_to(r)) for p in items]
            if not dry:
                for p in items:
                    if p.is_dir():
                        shutil.rmtree(p, ignore_errors=True)
                    else:
                        p.unlink(missing_ok=True)
                st["cleaned_at"] = _iso(n)
                changed = True
            result.append({"sid": sid, "freed_bytes": freed, "removed": removed})
            total += freed
        if changed:
            _write(path, data)
    return {"stories": result, "freed_bytes": total}


def _picks_path(cid: str, root: Path) -> Path:
    return root / "library" / "night" / cid / "picks.json"


def _load_picks(cid: str, root: Path) -> dict:
    p = _read(_picks_path(cid, root), None)
    if not isinstance(p, dict) or not isinstance(p.get("nights"), dict):
        return {"nights": {}}
    return p


def _free_name(trash: Path, name: str) -> Path:
    dest = trash / name
    if not dest.exists():
        return dest
    stem, suffix = Path(name).stem, Path(name).suffix
    i = 2
    while (trash / f"{stem} ({i}){suffix}").exists():
        i += 1
    return trash / f"{stem} ({i}){suffix}"


def trash_old_desktop(cid: str, root: Path | None = None, now: datetime | None = None,
                      dry: bool = False, trash_dir: Path | None = None) -> dict:
    """Move the unpicked delivered reels of old nights from the Desktop folder to the Trash."""
    r, n = _root(root), _now(now)
    cfg = _settings(cid, r)
    deliver = Path(os.path.expanduser(str(cfg["deliver_dir"]))).resolve()
    trash = Path(trash_dir) if trash_dir is not None else Path.home() / ".Trash"
    picks = _load_picks(cid, r)["nights"]
    limit = timedelta(days=float(cfg["keep_desktop_days"]))
    moved: list[str] = []
    skipped: list[str] = []
    for d, path, data in nights(cid, r):
        try:
            nd = datetime.strptime(d, "%Y-%m-%d")
        except ValueError:
            continue
        if n - nd <= limit:
            continue
        picked = (picks.get(d) or {}).get("picked")
        changed = False
        for st in data.get("stories") or []:
            if st.get("status") != "delivered" or st.get("sid") == picked:
                continue
            these: list[str] = []
            for f in st.get("files") or []:
                if not str(f).lower().endswith((".mp4", ".jpg")):
                    continue
                fp = Path(os.path.expanduser(str(f)))
                if not fp.exists():
                    continue
                try:
                    inside = fp.resolve().is_relative_to(deliver)
                except OSError:
                    inside = False
                if not inside:
                    skipped.append(str(f))
                    continue
                if dry:
                    moved.append(str(f))
                    continue
                trash.mkdir(parents=True, exist_ok=True)
                shutil.move(str(fp), str(_free_name(trash, fp.name)))
                moved.append(str(f))
                these.append(str(f))
            if these:
                st["trashed_at"] = _iso(n)
                st["trashed"] = these
                changed = True
        if changed:
            _write(path, data)
    return {"moved": moved, "skipped": skipped}


def _words(s: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", (s or "").lower()))


def posted_title_match(a: str, b: str) -> float:
    """How much two titles share, 0.0 to 1.0: the shared words over the shorter title's words, so a title posted
    with hashtags or a word added still matches."""
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / min(len(wa), len(wb))


def youtube_titles(cid: str, root: Path | None = None, limit: int = 15,
                   runner: Callable[..., Any] | None = None) -> list[dict]:
    """Newest public Shorts of the channel (id, title), or [] on any problem."""
    r = _root(root)
    try:
        ch = _read(r / "library" / "channels" / f"{cid}.json", {}) or {}
        handle = ((ch.get("accounts") or {}).get("youtube") or "").strip()
        if not handle:
            return []
        if not handle.startswith("@"):
            handle = "@" + handle
        ytdlp = os.environ.get("REEL_STUDY_YTDLP") or "yt-dlp"
        cmd = [ytdlp, "--flat-playlist", "-J", "--playlist-end", str(limit),
               f"https://www.youtube.com/{handle}/shorts"]
        run = runner or subprocess.run
        proc = run(cmd, capture_output=True, text=True, timeout=90)
        if proc.returncode != 0:
            return []
        data = json.loads(proc.stdout)
        return [{"id": e["id"], "title": e.get("title") or ""}
                for e in data.get("entries") or [] if e and e.get("id")]
    except Exception:
        return []


def read_picks(cid: str, root: Path | None = None, now: datetime | None = None,
               days: int = 10, youtube: list[dict] | None = None) -> dict:
    """Work out which of each night's reels was posted, and save picks.json."""
    r, n = _root(root), _now(now)
    picks = _load_picks(cid, r)
    posts_data = _read(r / "performance" / cid / "posts.json", {}) or {}
    posts = posts_data.get("posts") or []
    yt = youtube
    today = n.date()
    for d, _path, data in nights(cid, r):
        try:
            nd = date.fromisoformat(d)
        except ValueError:
            continue
        if nd >= today or (today - nd).days > days:
            continue
        delivered = [s for s in data.get("stories") or [] if s.get("status") == "delivered"]
        entry = picks["nights"].get(d) or {}
        if not delivered or entry.get("picked"):
            continue
        cands = [s["sid"] for s in delivered if s.get("sid")]
        picked, how = None, None
        hits = [p for p in posts if p.get("story") in cands]
        if hits:
            best = max(hits, key=lambda p: str(p.get("posted_at") or ""))
            picked, how = best["story"], "posts"
        else:
            if yt is None:
                yt = youtube_titles(cid, r)
            best_score = 0.0
            for s in delivered:
                for t in yt:
                    sc = max(posted_title_match(s.get(k) or "", t.get("title") or "") for k in ("title", "post_title"))
                    if sc >= 0.6 and sc > best_score:
                        best_score, picked, how = sc, s.get("sid"), "youtube"
        first = next((s.get("sid") for s in delivered if s.get("rank") == 1), None)
        agree = (picked == first) if (picked and first) else None
        picks["nights"][d] = {"picked": picked, "how": how, "checked_at": _iso(n),
                              "judge_first": first, "agree": agree, "candidates": cands}
    _write(_picks_path(cid, r), picks)
    return picks


def report(cid: str, root: Path | None = None, now: datetime | None = None, days: int = 7) -> str:
    """Plain-text summary of the last nights: reels, picks, agreement, rule differences, flags."""
    r, n = _root(root), _now(now)
    picks = _load_picks(cid, r)["nights"]
    since = n.date() - timedelta(days=days)
    lines: list[str] = []
    n_nights = delivered_total = picks_known = agree_n = 0
    dropped: list[str] = []
    rule_picked: dict[str, int] = {}
    rule_other: dict[str, int] = {}
    flags: list[str] = []
    for d, _p, data in nights(cid, r):
        try:
            nd = date.fromisoformat(d)
        except ValueError:
            continue
        if nd < since:
            continue
        n_nights += 1
        stories = data.get("stories") or []
        deliv = [s for s in stories if s.get("status") == "delivered"]
        delivered_total += len(deliv)
        for s in stories:
            if s.get("status") == "dropped":
                dropped.append(f'{d} "{s.get("title") or s.get("sid")}": {s.get("why") or "no reason noted"}')
            for fl in s.get("flags") or []:
                flags.append(f'{d} "{s.get("title") or s.get("sid")}": {fl}')
        pe = picks.get(d) or {}
        picked = pe.get("picked")
        parts = []
        for i, s in enumerate(sorted(deliv, key=lambda s: s.get("rank") or 99)):
            letter = "AB"[i] if i < 2 else str(i + 1)
            sc = f", score {s['score']}" if "score" in s else ""
            parts.append(f'{letter} "{s.get("title")}" (rank {s.get("rank")}{sc})')
        title = next((s.get("title") for s in deliv if s.get("sid") == picked), None) if picked else None
        tail = f"picked: {title or 'not posted yet'}"
        if picked:
            picks_known += 1
            if pe.get("agree") is True:
                tail += " [agree]"
                agree_n += 1
            elif pe.get("agree") is False:
                tail += " [disagree]"
        lines.append(f'{d}: {" | ".join(parts) or "nothing delivered"} -> {tail}')
        if picked and len(deliv) == 2:
            win = next(s for s in deliv if s.get("sid") == picked)
            lose = next(s for s in deliv if s.get("sid") != picked)
            wv, lv = win.get("verdicts") or {}, lose.get("verdicts") or {}
            for rid in set(wv) | set(lv):
                if wv.get(rid) == "pass" and lv.get(rid) == "fail":
                    rule_picked[rid] = rule_picked.get(rid, 0) + 1
                elif wv.get(rid) == "fail" and lv.get(rid) == "pass":
                    rule_other[rid] = rule_other.get(rid, 0) + 1
    out = [f"Night report for {cid} (last {days} days)", *lines, ""]
    out.append(f"Nights: {n_nights}; reels delivered: {delivered_total}; dropped: {len(dropped)}; "
               f"picks known: {picks_known}; judge agreed: {agree_n}")
    out += [f"  dropped {x}" for x in dropped]
    out.append("")
    out.append("Rules where the picked reel and the other differed:")
    rids = sorted(set(rule_picked) | set(rule_other))
    if not rids:
        out.append("  (none)")
    for rid in rids:
        out.append(f"  {rid}: picked passed/other failed {rule_picked.get(rid, 0)}x; "
                   f"picked failed/other passed {rule_other.get(rid, 0)}x")
    out.append("")
    out.append("Flags:")
    out += [f"  {f}" for f in flags] or ["  (none)"]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="reelgen.night.housekeeping")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("cleanup", "trash", "picks", "report"):
        sp = sub.add_parser(name)
        sp.add_argument("--channel", required=True)
        if name in ("cleanup", "trash"):
            sp.add_argument("--dry", action="store_true")
        if name == "report":
            sp.add_argument("--days", type=int, default=7)
    a = ap.parse_args(argv)
    if a.cmd == "cleanup":
        print(json.dumps(cleanup(a.channel, dry=a.dry), ensure_ascii=False, indent=2))
    elif a.cmd == "trash":
        print(json.dumps(trash_old_desktop(a.channel, dry=a.dry), ensure_ascii=False, indent=2))
    elif a.cmd == "picks":
        print(json.dumps(read_picks(a.channel), ensure_ascii=False, indent=2))
    else:
        print(report(a.channel, days=a.days))


if __name__ == "__main__":
    main()
