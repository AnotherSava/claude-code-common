---
name: user_terminal_setup
description: The user works in agterm on the Mac, with the Windows sessions as remote tabs attached to tmux; agwinterm is not their daily terminal
metadata:
  type: user
---

The user works in agterm on the Mac. The Windows box's Claude Code sessions show there as remote tabs, each attached to its tmux session. agwinterm is not the terminal they use day to day.

The status glyph in a tab's title comes from the dashboard, never from agterm's own statuses.

Both are corrections the user made on 2026-12-22 and 2026-12-23, after a design assumed otherwise.

**How to apply:** picture this setup when an answer depends on what the user sees or where they type, and trace a wrong glyph to the dashboard. The Windows sessions must stay viewable from Windows too: [[user_windows_agents_viewable_on_windows]]. A dashboard feature built on agterm still needs the agwinterm check in [[feedback_agterm_agwinterm_parity]].
