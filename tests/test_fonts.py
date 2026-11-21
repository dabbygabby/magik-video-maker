"""Fonts fetched from Google Fonts on demand (no network: the fetcher is faked)."""
from __future__ import annotations

import json

import pytest

from reelgen import fonts

TTF = b"\x00\x01\x00\x00" + b"x" * 64
CSS = "@font-face { font-family: 'X'; src: url(https://fonts.gstatic.com/s/x/v1/abc.ttf) format('truetype'); }"


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(fonts, "ROOT", tmp_path)
    monkeypatch.setattr(fonts, "GOOGLE_DIR", tmp_path / "assets/fonts/google")
    return tmp_path


def fetcher(have: set[tuple[int, int]], log: list[str], body: bytes = TTF, css: str = CSS):
    def fetch(url: str) -> bytes:
        log.append(url)
        if url.startswith(fonts.CSS_API):
            ital, wght = url.rsplit("@", 1)[1].split(",")
            if (int(ital), int(wght)) not in have:
                raise ValueError("400")
            return css.encode()
        return body
    return fetch


def test_install_writes_the_file_and_manifest_once(store):
    log: list[str] = []
    got = fonts.install("  Playfair   Display ", 680, True, fetch=fetcher({(1, 700)}, log))
    assert got == {"family": "Playfair Display", "weight": 700, "italic": True,
                   "file": "assets/fonts/google/PlayfairDisplay-700i.ttf",
                   "source": "https://fonts.google.com/specimen/Playfair+Display"}
    assert (store / got["file"]).read_bytes() == TTF
    assert log[0] == "https://fonts.googleapis.com/css2?family=Playfair+Display:ital,wght@1,700"
    assert json.loads((store / "assets/fonts/google/fonts.json").read_text()) == [got]
    again: list[str] = []
    assert fonts.install("Playfair Display", 700, True, fetch=fetcher(set(), again)) == got and again == [], "from disk"


def test_install_falls_back_to_the_nearest_style(store):
    log: list[str] = []
    got = fonts.install("Bebas Neue", 800, True, fetch=fetcher({(0, 400)}, log))
    assert (got["weight"], got["italic"]) == (400, False) and got["file"].endswith("BebasNeue-400.ttf")
    assert [u.rsplit("@", 1)[1] for u in log if u.startswith(fonts.CSS_API)] == ["1,800", "1,400", "0,800", "0,400"]


def test_install_refuses_bad_names_hosts_and_files(store):
    log: list[str] = []
    assert fonts.install("../../etc/passwd", fetch=fetcher({(0, 400)}, log)) is None and log == []
    assert fonts.install("Nope Sans", fetch=fetcher(set(), [])) is None
    elsewhere = CSS.replace("fonts.gstatic.com", "example.com")
    assert fonts.install("Mono", fetch=fetcher({(0, 400)}, [], css=elsewhere)) is None, "only Google's font host"
    assert fonts.install("Mono", fetch=fetcher({(0, 400)}, [], body=b"<html>not a font")) is None
    assert not (store / "assets/fonts/google").exists()


def test_clean_weight():
    assert [fonts.clean_weight(w) for w in (449, 451, 5, 2000, "bold", None)] == [400, 500, 100, 900, 400, 400]
