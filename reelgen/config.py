from __future__ import annotations

from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT: Path = Path(__file__).resolve().parent.parent


def load_config(path: Path | None = None) -> dict:
    p = Path(path) if path else ROOT / "config.yaml"
    if not p.exists():
        raise FileNotFoundError(f"config file not found: {p}")
    with p.open() as f:
        return yaml.safe_load(f) or {}


def load_env() -> None:
    load_dotenv(ROOT / ".env", override=False)
