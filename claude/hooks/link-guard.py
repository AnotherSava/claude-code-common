#!/usr/bin/env python3
"""Stop: send a reply back when it hands the user a `localhost` or `file://` link.

Such a link opens only on the machine that wrote it, and the user reads replies from either machine
and a phone. The rule in the global CLAUDE.md, that anything handed over to open gets a tailnet URL
from `shared/tailnet_publish.py`, is still missed when a dev server comes up or a report is written.
This hook continues the turn once, with `additionalContext` naming that script, so the model
publishes the target and gives the tailnet link in a follow-up. That output keeps the turn going
the way `decision: "block"` does, without the hook-error notice a block shows the user. It never
publishes anything itself: a front port is a claim the ports registry hands out (`ports.py
allocate`), which a hook has no way to make.

Reach: it reads `last_assistant_message` and checks only full URLs, `http(s)://` to localhost,
127.0.0.1, 0.0.0.0 or [::1], and any `file://` URL, written as plain text or as a markdown link.
Fenced blocks and inline code spans are skipped, because config values and commands legitimately
name loopback, so a link handed over inside backticks passes unseen. A reply the hook already
continued carries `stop_hook_active` and is never continued again, which keeps a stubborn reply
from looping.
"""

from __future__ import annotations

import json
import re
import sys
from functools import partial
from pathlib import Path

from _hooklog import append_event

LOG_PATH = Path.home() / ".claude" / "link-guard.log"
_log = partial(append_event, LOG_PATH)

FENCE = re.compile(r"^[ \t]*(```|~~~).*?(^[ \t]*\1|\Z)", re.S | re.M)
INLINE_CODE = re.compile(r"(`+)(?!`).+?(?<!`)\1", re.S)
LOOPBACK = re.compile(
    r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])(?![\w.-])[^\s)>\]\"']*", re.I
)
FILE_URL = re.compile(r"file://[^\s)>\]\"']*", re.I)


def _local_links(text: str) -> list[str]:
    """Every loopback or file URL in the prose of `text`, in order, without repeats."""
    prose = INLINE_CODE.sub(" ", FENCE.sub(" ", text))
    found = [m.group(0) for m in LOOPBACK.finditer(prose)] + [m.group(0) for m in FILE_URL.finditer(prose)]
    return list(dict.fromkeys(found))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict) or payload.get("stop_hook_active"):
        return 0
    message = payload.get("last_assistant_message")
    if not isinstance(message, str) or "://" not in message:
        return 0
    links = _local_links(message)
    if not links:
        return 0
    _log("continue", session=payload.get("session_id"), links=links)
    reason = (
        "Your reply hands the user a link that opens only on this machine: "
        + ", ".join(links)
        + ". Publish it on the tailnet with ~/.claude/skills/shared/tailnet_publish.py "
        "(`publish <file>` for a file; `publish-port` with a front port from `ports.py allocate` "
        "for a server) and give the printed URL in a short follow-up. If the address was only "
        "being discussed, not handed over to open, say nothing more."
    )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
