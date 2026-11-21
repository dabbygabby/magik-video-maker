"""Measure sound, voice, movement and captions for reels played before media.json existed.

    python backfill.py [--limit N] [--reels reel-003,reel-004] [--dry-run]

For every done job whose reel has no media.json and whose source is an Instagram link (a link job, or an uploaded
video whose details name its link): download the reel again exactly as the fetch stage does (game/fetch.py, the
creator's Edge login), make the 48 kHz mono audio the way breakdown.py does, measure it with the reel's kept
transcript and anatomy (media.measure), read its captions from screenshots (captions.read), keep
runs/<reel>/media/audio.wav and small.mp4 like the clean-up does, then delete the download. One reel at a time, about
10 s between downloads; it can be stopped and started again (reels with a media.json are skipped), and one reel that
fails is logged and the run goes on. Reads job files only with --dry-run.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import anatomy  # noqa: E402
import captions  # noqa: E402
import fetch  # noqa: E402
import media  # noqa: E402
import runner  # noqa: E402

PAUSE = 10.0          # seconds between two downloads
SLEEP = time.sleep    # tests replace it


def _load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def link_of(job: dict) -> tuple[str, str] | None:
    """(url, shortcode) of the Instagram link a job's reel came from, else None."""
    src = job.get("source") or {}
    for url in (src.get("url"), (job.get("meta") or {}).get("url")):
        found = fetch.find_links(url or "")
        if found:
            return found[0]
    return None


def todo(jobs: Path, runs: Path, reels: list[str] | None = None) -> tuple[list[dict], list[tuple[str, str]]]:
    """(reels to do, [(reel, why skipped)]) in job order. A dict has reel, job, url, code."""
    out, skipped = [], []
    for p in sorted(Path(jobs).glob("*/job.json")):
        try:
            job = _load(p)
        except (OSError, ValueError):
            continue
        reel = job.get("reel")
        if job.get("status") != "done" or not reel or (reels and reel not in reels):
            continue
        run = Path(runs) / reel
        if (run / "media.json").exists():
            skipped.append((reel, "already has media.json"))
        elif not (link := link_of(job)):
            skipped.append((reel, "not from an Instagram link"))
        elif not (run / "anatomy.json").exists():
            skipped.append((reel, "no anatomy.json"))
        else:
            out.append({"reel": reel, "job": job.get("id"), "url": link[0], "code": link[1]})
    return out, skipped


def make_audio(video: Path, wav: Path) -> None:
    p = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "48000",
                        "-c:a", "pcm_s16le", str(wav)], capture_output=True, text=True)
    if p.returncode != 0 or not wav.exists() or wav.stat().st_size == 0:
        raise RuntimeError("the audio could not be made: " + (p.stderr or "")[-200:])


def one(item: dict, runs: Path, log=print) -> dict:
    """Backfill one reel; returns {"media": True, "captions": True/error text}. Raises on a failure before media."""
    reel, run = item["reel"], Path(runs) / item["reel"]
    tr = anatomy.transcript(run)
    an = _load(run / "anatomy.json")
    tmp = Path(tempfile.mkdtemp(prefix="reel-backfill-"))
    try:
        video = Path(fetch.fetch_reel(item["url"], item["code"], tmp)["file"])
        wav = tmp / "audio.wav"
        make_audio(video, wav)
        res = {"version": media.VERSION, "made": media._now(), **media.measure(wav, video, tr, an)}
        (run / "media.json").write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        keep = run / "media"
        keep.mkdir(exist_ok=True)
        if not (keep / "audio.wav").exists():
            shutil.copyfile(wav, keep / "audio.wav")
        if not (keep / "small.mp4").exists():
            err = runner.make_small(video, keep / "small.mp4")
            if err:
                log(f"{reel}: small.mp4 not kept ({err})")
        out: dict = {"media": True}
        try:
            captions.read(reel, runs, video=video, log=lambda *_: None)
            out["captions"] = True
        except Exception as exc:  # noqa: BLE001
            out["captions"] = f"{type(exc).__name__}: {str(exc)[:150]}"
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def backfill(jobs: Path | None = None, runs: Path | None = None, reels: list[str] | None = None,
             limit: int | None = None, dry_run: bool = False, log=print, pause: float | None = None) -> dict:
    jobs, runs = Path(jobs or runner.JOBS), Path(runs or runner.RUNS)
    items, skipped = todo(jobs, runs, reels)
    for reel, why in skipped:
        log(f"{reel}: skipped ({why})")
    if limit is not None:
        items = items[:max(0, limit)]
    done, failed = [], {}
    for i, item in enumerate(items):
        if dry_run:
            log(f"{item['reel']}: would download {item['url']} and measure sound, voice, movement and captions")
            continue
        if i:
            SLEEP(PAUSE if pause is None else pause)
        try:
            r = one(item, runs, log)
            done.append(item["reel"])
            extra = "" if r["captions"] is True else f" (captions failed: {r['captions']})"
            log(f"{item['reel']}: done{extra}")
        except Exception as exc:  # noqa: BLE001
            failed[item["reel"]] = f"{type(exc).__name__}: {str(exc)[:200]}"
            log(f"{item['reel']}: failed ({failed[item['reel']]})")
    log(f"{len(items)} reel(s) {'to do' if dry_run else 'tried'}: {len(done)} done, {len(failed)} failed, "
        f"{len(skipped)} skipped")
    return {"todo": [x["reel"] for x in items], "done": done, "failed": failed, "skipped": skipped}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=None, help="at most this many reels")
    ap.add_argument("--reels", default=None, help="comma-separated reel ids, e.g. reel-003,reel-004")
    ap.add_argument("--dry-run", action="store_true", help="list what would be done; downloads nothing")
    a = ap.parse_args()
    reels = [r.strip() for r in a.reels.split(",") if r.strip()] if a.reels else None
    backfill(reels=reels, limit=a.limit, dry_run=a.dry_run)


if __name__ == "__main__":
    main()
