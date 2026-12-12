import json, sys, time, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, "/Users/saurabhdabral/Desktop/remotion.nosync")
from reelgen.config import load_config
from reelgen.llm import LLM

HERE = Path(__file__).resolve().parent
FR = HERE.parent / "design-study" / "frames"
REFS = [FR / "xCOZ8Z-hCeM/t_0.png", FR / "xCOZ8Z-hCeM/t_10.png", FR / "xDXp-jZulKg/t_3.png",
        FR / "ab_S83_8zTY/t_0.png", FR / "AOs3TONEQAU/t_0.png", FR / "LtNZC4Z6HA8/t_0.5.png"]
STYLE = (HERE / "prompts/style.md").read_text()
SCHEMA = {"type": "object", "properties": {"svg": {"type": "string"}, "notes": {"type": "string"}},
          "required": ["svg", "notes"]}

class ProbeLLM(LLM):
    def render_prompt(self, name, variables):
        text = (HERE / "prompts" / f"{name}.md").read_text()
        for k, v in variables.items():
            text = text.replace("{{" + k + "}}", v)
        return text

cfg = load_config()
llm = ProbeLLM(cfg, HERE / "llm")

def draw(name):
    t0 = time.time()
    out = llm.ask(name, {"style": STYLE}, schema=SCHEMA, model=cfg["model_bible"], effort="high",
                  max_tokens=64000, images=REFS, priority="critical")
    (HERE / "out" / f"{name}.svg").write_text(out["svg"])
    (HERE / "out" / f"{name}.notes.txt").write_text(out.get("notes", ""))
    return name, round(time.time() - t0), len(out["svg"])

names = sys.argv[1:] or ["probe_place", "probe_character", "probe_monster"]
with ThreadPoolExecutor(len(names)) as ex:
    for name, secs, size in ex.map(draw, names):
        print(f"{name}: {secs} s, {size/1024:.0f} KB", flush=True)
