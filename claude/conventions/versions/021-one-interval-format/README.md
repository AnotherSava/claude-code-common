---
title: An elapsed time, age or short duration reads as one rounded unit, seconds to years
asks: when a formatter switches from an interval to a calendar date past some age
optional: forks
---

## What changed

Every project writes an interval the same way: one unit, rounded to the nearest, where each unit from
seconds to months runs up to a last value and the next one then starts at 1. The smallest interval reads
`1s`.

The units, their last values, the rounding and the two forms, compact (`3h`) and spelled out (`3 hr`), are
in `~/.claude/memory/feedback_relative_timestamps.md`. Read it before migrating: this page does not repeat
the values.

The user set these ranges on 2027-01-01. The copies written before that round down, and they disagree
with each other: some have no seconds, none has weeks, and some stop at days or hours with no upper limit.

The reference code is `~/.claude/skills/shared/live_time.py`: `formatInterval` in `FORMAT_INTERVAL_JS`
for JavaScript, `compact_age` for Python. Both take their units from `INTERVAL_UNITS` and `YEAR_SECONDS`
in the same file, and hold the compact form only.

## Migrating an existing repo

1. **Find every function that turns a duration into one-unit text.** Searching for `formatInterval` is not
   enough, because the copies have many names: `ago`, `age`, `formatAgo`, `formatRelativeTime`,
   `fmtStopwatch`. Search the tracked source for names containing `ago`, `age`, `elapsed`, `interval`,
   `relative`, `duration` or `since`, for the texts `just now` and ` ago`, and for divisions by 60, 3600,
   86400 or their millisecond forms. Read each hit: it qualifies when its result holds one unit, compact or
   spelled out, and it is none of the formats that stay, listed under "When it does not apply". Leave those
   hits unchanged. Inline scripts in HTML pages count.
2. **Port the reference into one function per language** and have every site found in step 1 call it, so
   the repo does not hold two copies in one language. Keep the repo's own name for the function. In
   Python, round with `int(x + 0.5)`: `round()` takes a half to the even number and disagrees with the
   JavaScript at a boundary. Each site takes the form the memory names for its kind of text. A language that
   needs both forms has one function choose the unit and the value, and each form only adds its own unit
   words, so the cutoffs are written once. Anything printed as `just now` becomes the smallest value: `1s ago` in the
   compact form, `1 sec ago` in the spelled-out one.
3. **Ask the user where a formatter switches to a calendar date past some age**: keep the switch, or show
   the interval at every age?
4. **Read each caller.** The function returns the bare interval and the caller adds "ago", "left" or "for",
   so a caller that handled an empty result or added its own unit has to change. A countdown takes the same
   format.
5. **Check how often a live display refreshes.** An age shown in seconds changes every second, so a page
   that recomputes every 30 seconds shows a frozen `12s`. Recompute every second while any interval on
   show still counts seconds.
6. **Replace the tests that pin the old values**, and correct comments that describe the old rounding. Cover
   each boundary from both sides: for every unit with a last value, that value and one more of the same
   unit, along with zero and a negative interval. Where the repo has a test runner and the function had no
   test, add one.
7. **Close an open memo that asks only for this change**, if the repo's backlog holds one, with
   `python ~/.claude/skills/memo/memos.py done <slug>`. It moves the file to `.claude/memos/done/`. Never
   delete the memo: it may be untracked, and git could not restore it.
8. **Run the repo's tests and its commit gate.**

A linked worktree on another branch takes the change by merging the main branch. Do not repeat the
migration there.

## When it does not apply

- **No function in the repo turns a duration into one-unit text**, settled by step 1's search and by reading
  its hits. A search for `formatInterval` that finds nothing does not settle it.
- **Every hit is a different format**, which stays as it is:
  - a length in two units such as `11h 45m` or `3m20s`, including a formatter that prints one unit only
    when the other is zero, such as `2h` or `46m` beside `2h 5m`;
  - a length whose exact value the reader needs, such as the `90 minutes` of a session or an event's
    `7 days`, where rounding to `2 hr` or `1 week` would state a wrong length;
  - a fixed-unit measurement such as `1.42 s` or `350ms`;
  - a total kept in one unit such as hours watched;
  - a clock time.

## Continuing rule

None — this is a one-time migration.
