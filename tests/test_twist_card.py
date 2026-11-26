"""The twist card (plan card kind "twist"): pops in at its start, is visible half a second in, and is gone by its end.
Runs kit.js in headless Chrome on the animation test's page; skips without node, Chrome or the library."""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import tempfile

import pytest

from reelgen import character_demo as cd
from reelgen.config import load_config
from tests.test_smears import _bible, _browser, needs_chrome

PROBE = r"""<pre id="out"></pre><script>
try {
  const tl = window.__timelines.main, el = document.getElementById("card-twist"), out = {};
  [0.2, 1.5, 2.3, 2.5, 3.0].forEach((t) => { tl.time(t, false); out[t] = parseFloat(getComputedStyle(el).opacity); });
  document.getElementById("out").textContent = JSON.stringify(out);
} catch (e) { document.getElementById("out").textContent = JSON.stringify({ fatal: String(e && e.stack || e) }); }
</script></body>"""


@needs_chrome
def test_twist_card_is_visible_after_its_start_and_gone_by_its_end(tmp_path):
    bp = _bible(tmp_path / "story", "mohit")
    bible = json.loads(bp.read_text())
    plan, talk = cd.build_plan(bible["characters"][0], False, "twist-test")
    plan["duration"] = max(plan["duration"], 4.0)
    plan["cards"] = [{"kind": "twist", "text": "WOH TO KHUD THA", "start": 1.0, "end": 2.5}]
    job, project = cd.page(bp, "mohit", load_config(), plan, talk, job_id="pytest-twist-card")
    try:
        index = project / "index.html"
        index.write_text(index.read_text().replace("</body>", PROBE), encoding="utf-8")
        with tempfile.TemporaryDirectory() as prof:
            r = subprocess.run([_browser(), "--headless=new", "--disable-gpu", "--allow-file-access-from-files",
                                f"--user-data-dir={prof}", "--virtual-time-budget=20000", "--dump-dom", index.as_uri()],
                               capture_output=True, text=True, timeout=180)
    finally:
        shutil.rmtree(job.dir, ignore_errors=True)
    m = re.search(r'<pre id="out">(.*?)</pre>', r.stdout, re.S)
    assert m, r.stdout[-800:] + r.stderr[-800:]
    res = json.loads(html.unescape(m.group(1)))
    assert "fatal" not in res, res
    assert res["0.2"] == 0 and res["1.5"] == 1       # not yet; half a second after its start: shown
    assert res["2.5"] == 0 and res["3"] == 0       # gone by its end
