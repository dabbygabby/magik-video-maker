import sys, json, re, html, subprocess, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(ROOT))
from reelgen import render; from reelgen.config import load_config
HERE = Path(__file__).resolve().parent
browser = render.browser_path(load_config())
url = (HERE / "canvas_bench.html").as_uri()
flags = ["--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1", "--window-size=1080,1920"]

def run(extra):
    with tempfile.TemporaryDirectory() as ud:
        return subprocess.run([str(browser), f"--user-data-dir={ud}", *flags, *extra],
                              capture_output=True, text=True, timeout=180)

r = run(["--dump-dom", url])
m = re.search(r'<pre id="result">(.*?)</pre>', r.stdout, re.S)
if not m:
    sys.exit("no result in DOM; stderr: " + r.stderr[-800:])
data = json.loads(html.unescape(m.group(1)))
(HERE / "canvas_bench.json").write_text(json.dumps(data, indent=2))
print(json.dumps(data, indent=2))
run([f"--screenshot={HERE / 'canvas_bench.png'}", url])
