---
created: 2026-12-19 21:19:40
platform: macos
---

# Confirm the memos page's Start and Refine type into a remote tab's far session

The memos page (cmd+shift+m, claude/skills/memo/memos_panel.py) now works in remote-session tabs: it reads the far project's backlog over ssh through remote-session/mac/far-session.sh and cc-session.sh's memos word. Its Start and Refine icons type with agterm session.type into the tab's left pane, whose foreground is attach.sh, so the text has to travel through ssh and tmux into the far claude.exe, and the gate is the status glyph forwarded into the tab title (PROMPT_GLYPHS). None of that typing path was observed when it was built on 2026-12-19, because a test click sends a real prompt to the far session.

Next step, once the Windows checkout has pulled the change: open a remote tab whose far agent is idle, press cmd+shift+m, click Refine on a memo, and confirm '/refine <slug>' arrives in the far prompt and is submitted (the Return goes through). Then check the refusal: with the far agent working (blue glyph) a click shows the 'not at its prompt' HUD and types nothing.
