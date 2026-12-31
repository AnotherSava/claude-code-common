---
name: no-fleet-claude-md-size-rule
description: no conventions rule caps a project's CLAUDE.md size, decided 2026-12-31; reconsider when a second project passes 40,000 characters
metadata:
  type: project
---

No rule under `claude/conventions/rules/` caps the size of a project's `CLAUDE.md`. The shepherd session asked
whether there should be one; the session here decided against it, and the user kept that decision on 2026-12-31.

**Why:** only one project's file was over 40,000 characters, achievement-overlay's at about 58,600. This repo and the
dashboard repo already check their own file at commit. A cap across all repos would block achievement-overlay's commits
until its file is cut, and change nothing for the others.

**How to apply:** don't propose the rule again until a second project passes 40,000 characters. The cost accepted
meanwhile is that Claude Code gives no per-file warning below 150,000 characters on a 1M-context model, so a file can
grow to that size unnoticed; `claude/learnings/claude-code-instruction-file-size.md` has the thresholds.
