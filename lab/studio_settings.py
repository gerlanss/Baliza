"""Resolve workstation-specific studio settings outside the source tree."""
import json
import os
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[1] / "build" / "pawline-studio.local.json"


def setting(name):
    value = os.environ.get(name)
    if not value and LOCAL.is_file():
        value = json.loads(LOCAL.read_text(encoding="utf-8-sig")).get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Set {name} in the environment or in {LOCAL.name} under build/.")
    return value.strip()
