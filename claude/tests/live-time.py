#!/usr/bin/env python3
"""Cases for the interval formatter in `claude/skills/shared/live_time.py`, in both its languages.

`compact_age` and the `formatInterval` in `FORMAT_INTERVAL_JS` share one unit table and round separately, so every
case runs through both: each boundary from both sides, a half, zero and a negative interval. The expected texts are
written out from the table in the `feedback_relative_timestamps` memory, so a changed cutoff fails here until that
memory and these cases follow it. Needs node; its absence fails the run.

Usage:  python claude/tests/live-time.py
Exit:   0 every case reads as expected in both languages, 1 otherwise
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "claude", "skills", "shared"))
from live_time import FORMAT_INTERVAL_JS, compact_age  # noqa: E402 — needs the sys.path line above

MINUTE, HOUR, DAY = 60, 3600, 86400
WEEK, MONTH, YEAR = 7 * DAY, 30 * DAY, 365 * DAY

CASES: list[tuple[float, str]] = [
    (-5, "1s"), (0, "1s"), (20, "20s"),
    (45, "45s"), (46, "1m"), (90, "2m"), (150, "3m"),
    (45 * MINUTE, "45m"), (46 * MINUTE, "1h"),
    (18 * HOUR, "18h"), (19 * HOUR, "1d"),
    (5 * DAY, "5d"), (6 * DAY, "1w"),
    (3 * WEEK, "3w"), (4 * WEEK, "1mo"),
    (9 * MONTH, "9mo"), (10 * MONTH, "1y"),
    (2 * YEAR, "2y"),
]

script = f"{FORMAT_INTERVAL_JS}\nconsole.log(JSON.stringify({json.dumps([s * 1000 for s, _ in CASES])}.map(formatInterval)));"
from_js = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout)

failures = 0
for (seconds, want), js in zip(CASES, from_js):
    python = compact_age(seconds)
    good = python == js == want
    failures += not good
    print(f"{'ok ' if good else 'FAIL'} {seconds}s: expected {want}, Python {python}, JavaScript {js}")

print(f"{len(CASES) - failures} of {len(CASES)} intervals read the same in both languages")
sys.exit(1 if failures else 0)
