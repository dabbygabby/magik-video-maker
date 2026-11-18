"""Step 1 of a new story: design its characters and settings (S1 + S4 only) into work/<job>/bible.json.

    .venv/bin/python scripts/new_story_bible.py --video input/my.mp4 --transcript input/my.srt --job my-story-design \
        --style cartoon_stage

--style picks the style direction (prompts/styles/<name>.md: dark_storybook = the original dark look,
cartoon_stage = bang-motion's bright flat stages); the bible records it and every later stage follows it.

Calls Claude (Opus) for the bible and one SVG per character (~$1-2, ~3 min). Review characters/lineup.png after.
"""
import argparse
import time

from reelgen.config import load_config, load_env
from reelgen.job import Job
from reelgen.stages import s1_select, s4_bible

ap = argparse.ArgumentParser()
ap.add_argument("--video", required=True)
ap.add_argument("--transcript", required=True)
ap.add_argument("--job", required=True, help="job id, e.g. <story>-design")
ap.add_argument("--style", default="dark_storybook", help="style direction: a file in prompts/styles/")
a = ap.parse_args()
load_env()
cfg = load_config()
j = Job.load(a.job) if Job.exists(a.job) else Job(id=a.job, video=a.video, transcript=a.transcript, start=0.0,
                                                  duration=30.0, auto=False, bible=None)
j.extra["style"] = a.style
j.save()
t0 = time.time()
if not j.path("select.json").exists():
    s1_select.run(j, cfg)
s4_bible.run(j, cfg)
print(f"bible: work/{j.id}/bible.json ({time.time() - t0:.0f}s); look at work/{j.id}/characters/lineup.png")
