import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import anatomy  # noqa: E402
import db  # noqa: E402
import genres  # noqa: E402


def w(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(obj if isinstance(obj, str) else json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def an(reel, genre=None):
    d = {"reel": reel, "version": 1, "format": "story", "production": "animation"}
    if genre:
        d["genre"] = genre
    d.update({"measured": {}, "read": {"topic": "a ghost", "audience": "everyone", "structure": "s",
                                       "hook": {"said": "boo"}, "emotions": ["fear"], "ending": {"last_line": "end"}},
              "derived": {}})
    return d


class Fake:
    def __init__(self, genre="horror"):
        self.calls, self.genre = [], genre

    def __call__(self, blocks, schema, model=None):
        self.calls.append((blocks, schema, model))
        return {"data": {"genre": self.genre, "why": "because"}, "model": "m", "cost_usd": 0.01}


@pytest.fixture(autouse=True)
def _channels(tmp_path, monkeypatch):
    monkeypatch.setattr(genres, "CHANNELS_DIR", tmp_path / "_channels")


def test_all_genres_adds_channel_genre_before_other(tmp_path):
    ch = tmp_path / "ch"
    w(ch / "a.json", {"genre": " Cooking "})
    w(ch / "b.json", "not json")
    w(ch / "c.json", {"genre": "horror"})
    w(ch / "d.json", ["x"])
    got = genres.all_genres(ch)
    assert got[-2:] == ["cooking", "other"] and got.count("horror") == 1


def test_genre_of_prefers_anatomy_then_audit(tmp_path):
    runs = tmp_path / "runs"
    w(runs / "reel-001" / "anatomy.json", an("reel-001", "tech"))
    w(runs / "reel-002" / "anatomy.json", an("reel-002"))
    w(runs / "reel-003" / "anatomy.json", an("reel-003"))
    w(runs / "genres.json", {"reels": [{"reel": "reel-001", "genre": "comedy"}, {"reel": "reel-002", "genre": "news"}]})
    assert genres.genre_of(runs / "reel-001") == "tech"
    assert genres.genre_of(runs / "reel-002") == "news"
    assert genres.genre_of(runs / "reel-003") is None


def test_genres_by_reel_skips_sealed(tmp_path):
    runs = tmp_path / "runs"
    w(runs / "reel-001" / "anatomy.json", an("reel-001", "tech"))
    w(runs / "reel-002" / "anatomy.json", an("reel-002", "tech"))
    w(runs / "reel-002" / "seal.json", {"sealed": True})
    assert genres.genres_by_reel(runs) == {"reel-001": "tech"}


def test_classify_one_call_with_facts(tmp_path):
    runs = tmp_path / "runs"
    w(runs / "reel-001" / "anatomy.json", an("reel-001"))
    fake = Fake("horror")
    got = genres.classify("reel-001", runs, call=fake)
    assert got["genre"] == "horror" and got["why"] == "because" and got["cost_usd"] == 0.01
    assert len(fake.calls) == 1
    text = "\n".join(b["text"] for b in fake.calls[0][0])
    assert "a ghost" in text and "boo" in text and "animation" in text
    assert fake.calls[0][1]["properties"]["genre"]["enum"] == genres.all_genres()


def test_classify_rejects_unknown_genre(tmp_path):
    runs = tmp_path / "runs"
    w(runs / "reel-001" / "anatomy.json", an("reel-001"))
    with pytest.raises(ValueError):
        genres.classify("reel-001", runs, call=Fake("sports"))


def test_backfill_reuses_classifies_and_writes(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    w(runs / "reel-001" / "anatomy.json", an("reel-001", "tech"))
    w(runs / "reel-002" / "anatomy.json", an("reel-002"))
    w(runs / "reel-003" / "anatomy.json", an("reel-003"))
    w(runs / "reel-003" / "seal.json", {"sealed": True})
    before = (runs / "reel-002" / "anatomy.json").read_text(encoding="utf-8")
    fake = Fake("comedy")
    monkeypatch.setattr(genres, "CALL", fake)
    res = genres.backfill(runs, log=lambda *a: None)
    assert res["done"] == ["reel-002"] and res["reused"] == ["reel-001"] and not res["failed"]
    assert len(fake.calls) == 1
    after = (runs / "reel-002" / "anatomy.json").read_text(encoding="utf-8")
    old, new = before.splitlines(), after.splitlines()
    assert [x for x in new if x not in old] == ['  "genre": "comedy",'] and len(new) == len(old) + 1
    assert new.index('  "genre": "comedy",') == new.index('  "production": "animation",') + 1
    audit = json.loads((runs / "genres.json").read_text(encoding="utf-8"))
    assert [(r["reel"], r["genre"], r["source"]) for r in audit["reels"]] == [
        ("reel-001", "tech", "anatomy"), ("reel-002", "comedy", "backfill")]
    # a second run calls nothing
    genres.backfill(runs, log=lambda *a: None)
    assert len(fake.calls) == 1
    # force redoes
    genres.backfill(runs, force=True, log=lambda *a: None)
    assert len(fake.calls) == 3


def test_backfill_out_separate_from_runs(tmp_path, monkeypatch):
    runs, out = tmp_path / "runs", tmp_path / "out"
    w(runs / "reel-001" / "anatomy.json", an("reel-001"))
    w(out / "reel-001" / "anatomy.json", an("reel-001"))
    monkeypatch.setattr(genres, "CALL", Fake("mystery"))
    genres.backfill(runs, out, log=lambda *a: None)
    assert "genre" not in json.loads((runs / "reel-001" / "anatomy.json").read_text())
    assert json.loads((out / "reel-001" / "anatomy.json").read_text())["genre"] == "mystery"
    assert (out / "genres.json").exists() and not (runs / "genres.json").exists()


def test_backfill_records_failures(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    w(runs / "reel-001" / "anatomy.json", an("reel-001"))
    monkeypatch.setattr(genres, "CALL", Fake("sports"))
    res = genres.backfill(runs, log=lambda *a: None)
    assert "reel-001" in res["failed"] and not res["done"]


def test_anatomy_schema_has_genre():
    prop = anatomy.schema()["properties"]["genre"]
    assert prop["enum"] == genres.all_genres()


def test_db_carries_genre(tmp_path):
    runs = tmp_path / "runs"
    w(runs / "reel-001" / "anatomy.json", an("reel-001", "finance"))
    w(runs / "reel-001" / "vault" / "reel.json", {"source": "instagram"})
    book = tmp_path / "book.json"
    w(book, {"version": 1, "entries": [], "reels": [{"id": "reel-001"}]})
    dbp = tmp_path / "game.db"
    db.build(book, runs, dbp, playbook_path=tmp_path / "pb.json")
    con = db.connect(dbp)
    try:
        row = con.execute("SELECT genre FROM reels WHERE id='reel-001'").fetchone()
        assert row["genre"] == "finance"
        assert con.execute("SELECT genre FROM anatomies WHERE reel='reel-001'").fetchone()["genre"] == "finance"
        assert db._reel_dict(con.execute("SELECT * FROM reels WHERE id='reel-001'").fetchone())["genre"] == "finance"
    finally:
        con.close()
    assert db.has_column(dbp, "reels", "genre") and not db.has_column(dbp, "reels", "nope")
    assert not db.has_column(tmp_path / "missing.db", "reels", "genre")


def test_old_db_without_genre_reads(tmp_path):
    p = tmp_path / "old.db"
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE reels(id TEXT, source, creator, views INT, url, format, duration REAL, played, "
                "rulebook_version INT, status, rounds INT, scored_rounds TEXT, book_total REAL, twin_total REAL, "
                "lead REAL, book_ends REAL, twin_ends REAL, hook_book REAL, hook_twin REAL, hook_lead REAL, "
                "likes INT, comments INT, shares INT, share_rate REAL, views_per_day REAL, followers INT, "
                "views_per_follower REAL, posted TEXT, language TEXT, verified INT, reposts INT, like_rate REAL, "
                "account_type TEXT)")
    con.execute("INSERT INTO reels(id, status) VALUES ('reel-001', 'scored')")
    con.commit()
    con.close()
    assert not db.has_column(p, "reels", "genre")
    ro = db.connect(p)
    try:
        assert db._reel_dict(ro.execute("SELECT * FROM reels").fetchone())["genre"] is None
    finally:
        ro.close()
