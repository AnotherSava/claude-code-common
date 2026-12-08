---
name: feedback_user_decisions_in_config
description: A value the user decides for a feature (time, priority, target level) goes in the project's editable committed config, not in a code constant
metadata:
  type: feedback
---

When the user names a value for a feature they will want to tune, such as a schedule, a priority or a level to aim for, store it in the project's committed config file the user can edit, not as a constant in the code. Tests check that the file loads and covers what it must, not which values it holds, since a test pinning a value breaks on every legitimate edit.

On 2026-12-07 a bot project kept each task's priority as a code constant, plus a separate file of overrides from its settings page. The user asked "why do you hardcode priorities?", then had every task's priority, repeat rule and a target level (100) moved into one committed `config/tasks.json` that the settings page writes. Another time a run computes, such as a one-off's next due time, stays in ignored runtime state, since it changes on every run.

**Why:** a value the user decided is theirs to change, and keeping it in code makes every change a code edit, and splits one decision between a default and an override that can disagree.

**How to apply:** when writing a feature with a value the user chose, put it in the project's config (create one if none exists, committed); make a missing or unreadable entry fail loudly. Keep derived or per-run values out of it.
