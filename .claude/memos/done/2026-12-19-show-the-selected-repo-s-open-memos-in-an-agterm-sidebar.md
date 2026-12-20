---
created: 2026-12-19 13:29:45
platform: macos
---

# Show the selected repo's open memos in an agterm sidebar panel

Requested by the agterm session; decisions the user made 2026-12-19. Needs agterm v0.48.0 or later (the fork is on v0.48.0; the installed app was still v0.44.1 until a deploy and relaunch). v0.48.0 adds `agtermctl sidebar panel open --html FILE [--js] [--cwd DIR] [--height N] [--all-windows] | close | reload | collapse | expand`: one HTML page per window docked above the sidebar footer, clicks only (it never takes the keyboard), restored with its window, reported as `sidebarPanel` in `tree --json`. A panel page's `agterm.request(cmd, {target, args})` with no session target acts on the window's selected session. Reference: the "Sidebar panel" section of agterm's site/docs.html.

- Scope: the git root of the selected session's directory. A `session.selected` event hook (agterm hooks.conf) regenerates the page and runs `sidebar panel reload`; a session outside any repo shows that there is no backlog.
- Rows: every open memo, with its refined state from `detail: ready` (and `needs: user`) as memos.py already reads it; done memos are not shown.
- Buttons: Refine types `/refine <slug>` into the selected session; Start types a prompt that starts that memo there; Edit opens the memo file in an editor overlay on the selected session (`session.overlay.open` with $EDITOR on the `memos.py path` file). Typing goes only to a session whose foreground is claude, otherwise a HUD says why. Consider `session paste --stdin` (v0.45) for multi-line prompts.
- View button: opens the memo file as a markdown page companion under the selected session, `agtermctl session overlay open --markdown <memos.py path file> --companion --target <selected session>` (agterm v0.47.1+, #1244). It renders in the terminal's theme, shows the frontmatter as a code block, stays in the sidebar and comes back after a relaunch. It is read-only, and agterm's docs do not say it follows edits to the file, so a memo rewritten by /refine needs that page reloaded.
- Toggle: a keymap.conf custom command on cmd+shift+m that opens the panel, or closes it when `tree` shows one.
- Where it lives: with the memo skill (memos.py page rendering or a sibling script); agterm itself needs no change.

macOS only by the user's choice: it is a convenience over `memos.py page`, which already works on both machines, and agwinterm has no sidebar panel. The exception is recorded in the agterm/agwinterm parity memory.

## Redesign: over the session's right split pane (2026-12-19)

The user wants the memos on the right at full height, where the sidebar panel sits bottom-left at sidebar width and agterm caps it at 40% of the sidebar. So the page is a pane overlay, `agtermctl session overlay open --html FILE --js --chromeless --pane right --target <session>`, and this replaces the sidebar panel decisions above:

- Toggle (cmd+shift+m): on the session it fires in, close the memos page when `htmlOverlays` shows it over the right pane; otherwise split the session (vertical) where it has no split, show a hidden one, and open the page over the right pane.
- Closing the page puts the split back: the toggle closes a split it created, hides again one it showed, and leaves one that was already showing. It records which in `~/.local/state/agterm/memo-panel/<session>.split`.
- Scope is per session: the page lists that session's git root as it stood when the page opened. No `session.selected` or `status` hook and no `sidebar panel reload`; toggling twice reads the backlog again.
- Each row has one icon at the right of its first line, acting on the page's own session, named explicitly: Start (play) on a ready memo and Refine (pencil) on any other, never both, typing into its left pane when that pane's foreground is claude. There is no Edit or View button, by the user's choice: clicking a memo's title expands its body inside its row, and clicking again folds it.
