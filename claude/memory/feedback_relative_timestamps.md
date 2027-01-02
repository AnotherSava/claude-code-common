---
name: feedback_relative_timestamps
description: How an elapsed time or age is written everywhere — one rounded unit from seconds to years, with the cutoffs between units — and past timestamps as that interval with the exact stamp on hover
metadata:
  type: feedback
---

Any elapsed time, age, dwell timer or duration shown at a glance is one unit, rounded to the nearest. The user set these ranges on 2027-01-01 to unify the format across projects:

| Unit | Values shown | Compact | Spelled out |
|---|---|---|---|
| seconds | 1–45 | `20s` | 20 sec |
| minutes | 1–45 | `23m` | 23 min |
| hours | 1–18 | `3h` | 3 hr |
| days | 1–5 | `2d` | 2 days |
| weeks | 1–3 | `1w` | 1 week |
| months | 1–9 | `4mo` | 4 months |
| years | 1 and up | `2y` | 2 years |

- Round first, then check the range: the last value of each unit is shown, and the next step is 1 of the next unit. `45s` is followed by `1m`, and `18h` by `1d`. Comparing the exact interval with the limit instead makes `45s` unreachable for a whole number of seconds.
- A month is 30 days, a year 365.
- The smallest value is 1, so zero and a negative interval (a clock a few seconds out of step) read `1s`.
- Months are `mo`, never a capital `M`: a column where minutes and months differ only by one letter's case gets misread.
- The function returns the bare magnitude, and the caller adds "ago", "left" or "for".
- Use the compact form in apps and dense lists, and the spelled-out form inside a sentence or a game's UI whose own words are spelled out.

Port `formatInterval` from `skills/shared/live_time.py` in the dotfiles repo, which also holds it in Python as `compact_age`. A project with an older copy, rounding down and without seconds or weeks, is out of date: replace the copy and its tests. A length that needs two units, such as a flight's `11h 45m` or a film's runtime, is a different format and stays as it is. So is a length whose exact value the reader needs, such as a 90-minute session or an event's day count.

A past timestamp in a UI reads as that interval — "3h ago", "2d ago" — with the exact stamp on the same element's `title` for hover.

**Why:** the interval is what a reader actually wants from a past event, and the exact instant is wanted rarely enough that hover is the right place for it — which also frees the visible column to be narrow.

**How to apply:** relative in the text, absolute in `title`, on the same span. Read the clock **once per page**, not per row, or two rows written by the same event disagree about how long ago it happened. In a Next 16 render body that clock read trips `react-hooks/purity` — use a `nowMs()` wrapper in a lib module rather than a per-call-site disable (see the `nextjs-react-hooks-purity` learning). Related: [[feedback_minimal_ui_chrome]].

**A generated artifact has no second render, so the interval has to recompute itself.** The relative-interval rule assumes a page that renders again; a static HTML file written to disk does not, so an interval baked in at write time is simply wrong from the next minute onward — a report reading "scanned 8m ago" still reads it tomorrow. Asked about exactly that on 2026-09-14: *"'scanned 8 mins ago' is not correct - can it show interval dynamically instead?"*

- Embed the epoch on the element (`data-ts`) and compute the text in the page: on load, on a ~30s interval (every second while the text counts seconds), and on `visibilitychange`. That last one is not optional — a backgrounded tab throttles timers hard, so a page returned to after hours shows whatever it last managed to render.
- Write the server-side value too, as the no-JS fallback, and render both through the **same** ported `formatInterval` so the two cannot disagree at a boundary.
- The same trap in the other direction: a value printed **once** to a terminal is a snapshot by nature and is correctly frozen. Don't add machinery there.

**A request that names a precision is asking for the absolute stamp, not the interval.** The relative interval is the default, and a unit in the ask overrides it: `formatInterval` keeps one unit, so "3h ago" answers at hour granularity and cannot satisfy a request made to the minute. Reverse the pair — absolute in the text, interval in `title`, same span — rather than reading the precision as a detail of the same design. Asked for on What's Next's download release list on 2026-10-04, in the words *"start timestamp (which probably should be included too - up to minutes)"*; it was built relative-first anyway, and the offer to switch was taken.
