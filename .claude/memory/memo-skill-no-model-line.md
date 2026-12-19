---
name: memo-skill-no-model-line
description: The /memo skill carries no `model:` line on purpose, so a refine or start picked on its page runs on the session's model, not Haiku
metadata:
  type: project
---

The `/memo` skill has no `model:` line in its frontmatter, and the user decided on 2026-12-18 to keep it that way. It used to run on Haiku to keep captures cheap.

**Why:** the backlog page's refine choice hands the memo to `/refine` through the Skill tool, and a skill invoked that way runs on the invoking turn's model whatever its own `model:` says. A Haiku `/memo` therefore ran the `/refine` interview on Haiku, and also implemented a memo picked with `start` on Haiku, which matters now that a ready memo is implemented without asking. The measurement is in `claude/learnings/claude-code-model-default-persistence.md`.

**How to apply:** don't re-add `model: haiku` to cut the cost of a typed `/memo <text>` capture; that cost was accepted. The model-free `memo` shell command (`memos.py page-or-add`) is the cheap capture path. Related: [[user_memo_access_paths]].
