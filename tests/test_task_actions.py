"""Every action the worker runs is one the Task model accepts (templates_add, template_reread and story_readback
were missing, so the studio's "Add templates" failed before its task was created; 2026-11-30)."""
import re
from pathlib import Path

from reelgen.studio import schemas, story_steps


def test_every_worker_action_is_a_task_action():
    src = Path("reelgen/studio/worker.py").read_text()
    block = src.split("actions = {", 1)[1].split("}", 1)[0]
    actions = set(re.findall(r'"([a-z_]+)":', block)) | set(story_steps.ACTIONS)
    allowed = set(schemas.Task.model_fields["action"].annotation.__args__)
    assert actions - allowed == set()
