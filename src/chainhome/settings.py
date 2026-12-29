"""What can be changed from the page instead of the environment. Never the keys.

The page has no password: whoever reaches it, inside the home network, can change these few
things, and CHAINHOME_SETTINGS=false closes it. A value saved here counts more than the one in
the environment; taking it away brings the other back.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

EDITABLE = ("LAT", "LON", "TRIPS", "STATIONS", "DISABLED", "ALERTS", "ALERTS_NIGHT")
LONGEST = 4000


def path() -> Path:
    return Path(os.environ.get("CHAINHOME_DATA_DIR", "").strip() or "/data") / "settings.json"


def saved() -> dict[str, str]:
    try:
        doc = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in doc.items() if k in EDITABLE and isinstance(v, str)} \
        if isinstance(doc, dict) else {}


def write(values: dict[str, str]) -> None:
    file = path()
    part = file.with_suffix(".part")
    part.touch(mode=0o600)
    part.write_text(json.dumps(values, ensure_ascii=False, indent=1), encoding="utf-8")
    part.replace(file)


def change(asked: Any) -> dict[str, str]:
    """The saved values after a request: text sets one, null takes it away."""
    if not isinstance(asked, dict) or not asked or not set(asked) <= set(EDITABLE):
        raise ValueError(f"only these can be changed: {', '.join(EDITABLE)}")
    values = saved()
    for name, value in asked.items():
        if value is None:
            values.pop(name, None)
        elif isinstance(value, str) and len(value) <= LONGEST and "\x00" not in value:
            values[name] = value.strip()
        else:
            raise ValueError(f"{name} must be text")
    return values
