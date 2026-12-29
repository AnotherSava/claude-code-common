---
name: feedback_no_manual_step_for_reversible
description: In the user's own automation, an action that can be undone runs and reports; do not design in a manual step for safety
metadata:
  type: feedback
---

When designing the user's own automation, do not add a manual step or an approval for safety when the action can be undone. Let it run and report what it did, with a notification where the result matters.

**Why:** designing a bridge that hands another app's requests to Claude Code sessions, the user turned down two such steps on 2026-12-24: "i also want to make it convenient for me to use, and starting sessions manually doesn't help it" and "let it apply on its own, i don't see any irreversible changes there". Applying this beyond that bridge is Claude's generalisation, which the user approved saving.

**How to apply:** for each manual step in a design, ask what it protects and whether that can be undone. This is about what a design asks of the user later. It loosens no standing rule on what Claude itself asks before doing: commits, pushes, publishing, messages to people, permission settings and taking over the machine keep theirs.
