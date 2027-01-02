#!/usr/bin/env python3
"""Relative timestamps for a generated HTML page: "3h ago" in the text, the exact stamp on hover.

A page written to disk renders once, so an interval baked in when the file is written goes on asserting the age it
had at that moment: a report generated eight minutes ago went on claiming "8 mins ago" indefinitely. `rel_time`
therefore puts the epoch on the element, and `LIVE_TIME_SCRIPT`, placed once at the foot of the page, recomputes
every such element on load, every thirty seconds (every second while one still counts seconds), and whenever the tab
comes back into view. The text `rel_time` writes is the fallback for a page whose script does not run, correct at the
instant of writing.

`compact_age` and `formatInterval` in `FORMAT_INTERVAL_JS` are one function in two languages, and the reference every
project's own copy is ported from. Both read their units from `INTERVAL_UNITS` and `YEAR_SECONDS`. The rules are in the
`feedback_relative_timestamps` memory, whose line in the memory index repeats the last values: a change here is a change
to both.
"""

from __future__ import annotations

import html
import json
import time
from datetime import datetime

# Each unit's length in seconds, and the last value shown in it: 45s is followed by 1m, 18h by 1d. Years have no last.
INTERVAL_UNITS = [("s", 1, 45), ("m", 60, 45), ("h", 3600, 18), ("d", 86400, 5), ("w", 604800, 3), ("mo", 2592000, 9)]
YEAR_SECONDS = 31536000

# The JavaScript half on its own, for a page with a script of its own.
FORMAT_INTERVAL_JS = """const formatInterval = (ms) => {
  const sec = ms > 0 ? ms / 1000 : 0;
  // Each unit's length in seconds, and the last value shown in it.
  const units = __INTERVAL_UNITS__;
  for (const [unit, length, last] of units) {
    const value = Math.max(1, Math.round(sec / length));
    if (value <= last) return `${value}${unit}`;
  }
  return `${Math.round(sec / __YEAR_SECONDS__)}y`;
};""".replace("__INTERVAL_UNITS__", json.dumps(INTERVAL_UNITS)).replace("__YEAR_SECONDS__", str(YEAR_SECONDS))

# A page built with str.format must take this through a slot rather than inline it: format reads every brace in a
# script as a field and fails on the first one.
LIVE_TIME_SCRIPT = """<script>
(() => {
__FORMAT_INTERVAL__
  let timer;
  const tick = () => {
    clearTimeout(timer);
    const now = Date.now();
    let countsSeconds = false;
    for (const el of document.querySelectorAll('.rel[data-ts]')) {
      const ts = Number(el.dataset.ts);
      if (!Number.isFinite(ts)) continue;
      const interval = formatInterval(now - ts);
      el.textContent = interval + (el.dataset.suffix || '');
      if (interval.endsWith('s')) countsSeconds = true;
    }
    timer = setTimeout(tick, countsSeconds ? 1000 : 30000);
  };
  tick();
  // A backgrounded tab throttles timers hard, so a page returned to after hours
  // would show whatever it last managed to render. Recompute on the way back in.
  document.addEventListener('visibilitychange', () => { if (!document.hidden) tick(); });
})();
</script>""".replace("__FORMAT_INTERVAL__", FORMAT_INTERVAL_JS)


def local_stamp(epoch: float) -> str:
    """An absolute timestamp in this machine's local time, for hover text.

    Epochs are absolute, so a peer's timestamp converts correctly here even
    though it was taken under a different clock and time zone.
    """
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M") if epoch else ""


def compact_age(seconds: float) -> str:
    """Format a delta as 20s / 5m / 3h / 2d / 1w / 4mo / 1y; a delta at or below zero reads 1s."""
    seconds = max(0.0, seconds)
    for unit, length, last in INTERVAL_UNITS:
        # Python's round() takes a half to the even number, where the script's Math.round takes it up.
        value = max(1, int(seconds / length + 0.5))
        if value <= last:
            return f"{value}{unit}"
    return f"{int(seconds / YEAR_SECONDS + 0.5)}y"


def rel_time(epoch: float, suffix: str = " ago") -> str:
    """A relative timestamp the page keeps current by itself, as an HTML span; empty when there is no epoch."""
    if not epoch:
        return ""
    return (f'<span class="rel" data-ts="{int(epoch * 1000)}" data-suffix="{html.escape(suffix)}"'
            f' title="{html.escape(local_stamp(epoch))}">{html.escape(compact_age(time.time() - epoch))}{html.escape(suffix)}</span>')
