"""The JSON-lines event log the hooks keep under `~/.claude/<hook>.log`.

Each line is one event with a local timestamp that carries its UTC offset. Writing is best effort: a
hook must never fail because its log could not be written, so every error here is swallowed.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


def append_event(path: Path, event: str, **data: object) -> None:
    try:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": datetime.now().astimezone().isoformat(), "event": event, **data}) + "\n")
    except Exception:
        pass
