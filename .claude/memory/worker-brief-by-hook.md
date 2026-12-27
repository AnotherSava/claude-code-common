---
name: worker-brief-by-hook
description: The worker brief reaches its session through the worker-brief SessionStart hook, decided 2026-12-26 with the shepherd; a dashboard open-with-text route is the kept alternative
metadata:
  type: project
---

A worker's brief is written into its worktree's git dir by `claude/skills/worker/scripts/worker.py` and handed to every session started there by `claude/hooks/worker-brief.py`. Decided by the user on 2026-12-26, after the Windows shepherd session reviewed both options, so that `!worker <slug>` needs no model turn and the brief survives a `/clear` or a compaction.

The alternative was a `text` field on the dashboard's `/api/session/open`. It is a route-only change, since `session_launcher::open_and_wait` already returns the new session's inbox, and it is the route to take if a script ever has to start a turn in the session it opens. It needs a dashboard release on both machines before the script can rely on it.

**Why:** hook context starts no turn, so the `worker` skill still sends one start line by `SendMessage`; a bare `!worker` run waits for the user's first message in the worker's tab.

**How to apply:** don't re-propose moving the brief into a first message unless a script must start the worker's turn itself; then take the dashboard route above.
