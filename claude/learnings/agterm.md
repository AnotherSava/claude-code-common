# agterm

Things about agterm that its bundled skill does not cover. The skill itself is comprehensive; read it
first (`~/.claude/skills/agterm/SKILL.md`), and read this for what it cannot carry.

## Do not edit the bundled skill — it is vendored, and your edit dies at the next upgrade

`claude/skills/agterm/` in the dotfiles repo is **vendored third-party content**, byte-identical to
`/Applications/agterm.app/Contents/Resources/agterm/`, shipped inside the Homebrew cask and **rewritten
in full on every `brew upgrade`**. It is deliberately gitignored (`claude/skills/*` with a whitelist of
the user's own skills) and declared in `claude/untracked-skills.local.txt` with that reason.

Three consequences:

- An edit there is silently reverted by the next cask upgrade, and breaks the byte-identity invariant
  meanwhile.
- It never appears in `git status`, because an ignored path does not — so no commit flow will mention it,
  and nothing will tell you the edit was lost.
- A note you want to keep about agterm belongs **here**, in a tracked learning, not in that file.

Restore it with `cp /Applications/agterm.app/Contents/Resources/agterm/SKILL.md ~/.claude/skills/agterm/SKILL.md`
and confirm with `diff` that the two are identical again.

The general shape, worth carrying beyond agterm: before editing anything under a `skills/` tree, check
whether that directory is tracked. `git ls-files --error-unmatch <dir>` answers it in one command, and
`git check-ignore -v <path>` names the rule and line that excludes it.

## `ok` from `session type` means accepted, not submitted

The documented way to send a message to another session is to type the text and then submit it:

```bash
tr -d '\n' < msg.txt | agtermctl session type --stdin --select --target <ID>
printf '\r'          | agtermctl session type --stdin --target <ID>
```

Both calls return `ok` — and the text can still be sitting unsent on the prompt line. Observed
2026-08-26 on a session receiving a long single-line brief: the paste arrived as a bracketed
`[Pasted text #N]` and the carriage return did not take. `ok` reports that the control socket accepted
the command, never that the program consumed the line.

So the send is not finished until you have looked:

```bash
agtermctl session text --target <ID> --lines 12
```

If the message is still on the `❯` prompt line rather than scrolled above it, send `\r` again. Two of
three sends took first time in that session and one did not, so this is intermittent — which means
verifying every send is the only reliable policy. It costs one command; skipping it costs a message the
other agent never receives while you believe it did.

Related: newlines in the payload each submit separately, so a multi-line brief becomes N premature
Enters — strip them (`tr -d '\n'`) and send one long line. The bundled skill covers that part.

**None of this applies to messaging another Claude Code session any more.** Claude Code ships a native
cross-session channel — `ListAgents` / `SendMessage`, delivered over a per-session socket — so a
Claude → Claude message needs no typing, no `\r`, and no pane read-back, and it reports
delivered / held / refused back to the sender. Verified 2026-08-30; see
`claude-code-cross-session-messaging.md`, and the `peer` skill for reaching a session on the other
machine, which goes through the dashboard relay rather than a pane over SSH. The `session type` route remains the answer only for driving a
program that is *not* a Claude Code session.

## The OSC title *is* the session name, and agterm never writes one itself

`displayName = customName ?? oscTitle ?? cwd basename`. So whatever a program writes as the terminal
title (`\033]0;…\007`) becomes the session's name in the sidebar row, the titlebar and OS window title,
the Dashboard grid caption, the Ctrl-Tab switcher, the command palette, the recent-sessions list, the
Dock menu, the rename seed, `agtermctl tree --json .name`, and the `{AGT_SESSION_NAME}` custom-command
token. There is no setting to ignore or hide it. Emoji, brackets and `%` survive verbatim — only C0/DEL
are stripped.

Two consequences worth planning around:

- An external status writer (a widget mirroring agent state onto tab titles) effectively **renames**
  every agterm session it touches. That is usable as a feature, not just a hazard. To keep a stable
  label anyway, double-click-rename the session: a `customName` outranks the OSC title. The OSC string
  then still shows as the row's *subtitle* wherever `oscTitle != displayName`.

  The flip side is silent, and it cost hours on 2026-08-29: a row renamed once is **permanently dark**
  for status, because `Session.displayName` returns `customName` before it ever consults the title
  (`agtermCore/Sources/agtermCore/Session.swift:389`). The writer keeps succeeding the whole time — the
  OSC reaches the pty, agterm stores it, `agtermctl tree --json` reports it under `.title` — and the row
  just never shows it. So diagnose from agterm, not from the writer: run `agtermctl tree --json` and
  compare `.name` against `.title` across every row. Equal everywhere means the writer is healthy; the
  one row where `.name` differs and reads like a bare cwd basename is the renamed one. The published
  node carries no `customName` key at all, so its absence proves nothing — confirm against the persisted
  snapshot at `~/Library/Application Support/agterm/windows/<window-id>.json`.

  **The `.name` vs `.title` comparison gives a false negative when the pin was captured from the status
  writer's own output**, which is the likely case if the rename happened by accident rather than on
  purpose. Seen 2026-08-30: `customName` was the literal `🔵 tauri-dashboard`, emoji included, so every
  time the row sat in the writer's blue/Working state `.name == .title` and every row looked healthy —
  the row read as a full status title, not the "bare cwd basename" the `agtermctl tree --json` paragraph suggests looking
  for. The discriminator that always works is a **unique** marker: write
  `printf '\033]0;UNIQUE-XYZ\007' > /dev/ttysNNN` and re-read the tree **within about a second**, before
  the status writer's next pass overwrites it (a 3s wait already lost it, twice). Pinned shows
  `.title` moving to `UNIQUE-XYZ` while `.name` stays put; healthy shows both. Do not conclude anything
  from a sample taken while the writer may have just refreshed — that misreading produced two wrong
  diagnoses in a row (a "wedged escape parser", then a retraction of the correct answer).

  Clear it with
  `agtermctl session rename "" --target <id>`: `AppStore.renameSession` runs
  `TerminalText.sanitized(name).trimmedOrNil`, so an empty string sets `customName` to nil and the row
  returns to title-driven naming.
- **An empty title no longer clears the old one.** On agterm 0.48.0 (measured 2026-12-23) `printf '\033]0;\007' >
  /dev/ttysNNN` leaves the previous title standing, while `printf '\033]0; \007'` replaces it with a
  single space. Earlier builds trimmed an empty title to nil and fell back to the cwd basename; do not
  count on that. A writer that blanks a tab when its agent exits leaves the last title on the dead tab,
  so read whether an agent still runs from the `tree` node (see the `foregroundShell` note under typing
  a built-in command) rather than trusting the title alone.

agterm is a **cooperative host** here — it ships `shell-integration-features = no-cursor,no-title` and
its own sources contain no escape-sequence writes, so nothing on its side clobbers an external writer.
Do not add `title` back to `shell-integration-features` in either the agterm-scoped ghostty config or
`~/.config/ghostty/config`: the shell would rewrite the title on every prompt and every command start.
An incoming title also fires **no** side effects — no unseen badge, no notification, no sound, no
auto-follow, no tree-change event — so a widget reasserting a title every few seconds is free.

## Agent status: one source only, and the installer re-adds hooks you removed

**Help ▸ Install Agent Status Hooks…** merges four Claude Code hooks into `~/.claude/settings.json`
(plus Codex/Pi/OpenCode equivalents) to drive a 4-value sidebar glyph: idle / active / completed /
blocked. Its docs treat agterm's glyph and an external status source as **alternatives, not layers**.
The glyph's only writer is the `session status` control command, so deleting the hooks leaves it idle
forever — and idle collapses its width to zero, so the row reclaims the space.

What goes dark with it: ⌃⌥↑/↓ attention navigation and `session go next-attention|prev-attention`, the
titlebar attention bell and its popover, the ⌃⇧I attention palette, auto-follow-to-blocked, the Blocked
sound, and the Dashboard grid's status-coloured caption pills. Nothing else depends on status — the
indicator is never persisted, restore-command capture is native, and naming is customName/OSC/cwd.

**The installer is not safely re-runnable.** Its skip-probe matches the wrapper's *literal absolute
path*, so an entry written as `$HOME/.config/agterm/agent-status/…` does not match and the merge
**appends a second copy** of every event — including `active --blink` entries you deliberately removed,
without any `async: true` or `[ -n "$AGTERM_SESSION_ID" ]` guard you added. The same run also wipes and
re-copies `~/.config/agterm/agent-status/`, destroying local edits to the wrapper. There is **no
uninstall path** anywhere in agterm; recovery is the `.bak` it leaves beside `settings.json`. So:
decline it on upgrade, and remove hooks by editing `settings.json`, not by neutering the wrapper.

Current setup (2026-08-27): agterm's Claude hooks are **removed** on this machine — the
claude-code-dashboard owns status display, because agterm's four values cannot express its `Waiting` or
`Error` states. agterm's shell integration is not a silent second source: its agent regex
(`gemini|cursor-agent|aider|crush|goose`) deliberately excludes Claude Code.

### When PR #461 ships, decline it

An agent spawned from inside a session inherits the spawner's whole `AGTERM_*` set, so its own hooks
repaint the **spawner's** row. Upstream accepts this (Discussion #456: *"the ownership guard: the bug is
mine"*); the fix is PR #461, a ppid-walk that silences a hook when it counts more than one agent binary
up the chain. With Claude Code's agent view enabled, carriers include its background daemon,
`claude daemon run --origin transient`, which no user launches, so the documented `env -u` prevention
has no application point and the daemon outlives the pane you would restart. This dotfiles repo's
`settings.json` sets `"disableAgentView": true` (what it turns off:
[claude-code-agent-view-settings.md](claude-code-agent-view-settings.md)); the decline-the-installer advice holds regardless.

The counter-intuitive part: **when a release containing #461 appears, the action here is to decline the
installer, not to adopt the fix.** With zero hook entries present, #461's byte-exact migration finds
nothing to rewrite, so the ordinary merge path just adds fresh hooks — it is a precondition for safely
*re-installing* what was deliberately removed, not a mitigation for anything currently running. It also
only covers the hook lane; the skill still teaches agents `--target "$AGTERM_SESSION_ID"` directly, which
no file in that PR touches.

Do not scrub `AGTERM_SESSION_ID` as a workaround either: unset, the skill's `--target
"$AGTERM_SESSION_ID"` call sites expand to empty and agtermctl falls back to `--target active` — trading
a fixed wrong pane for whichever pane you happen to be looking at, on `type`, `close` and `split close`.

## Creating a session that runs a program *and* survives it

`session new --command` is the documented launcher (typing is not — see "`ok` from `session type` means accepted, not submitted"), but on its own it is the
wrong shape for anything long-lived. The flags disagree with what you probably want:

| form | what you get when the program exits |
|---|---|
| `--command "prog"` | the **session closes**. `--command` replaces the login shell, so the session's process *is* `prog`. |
| `--command "prog" --wait` | libghostty's press-any-key prompt with the final output intact, then it closes. Good for reading a build's last lines; not a session. |
| `--command "zsh -ilc 'prog; exec zsh -i'"` | a live interactive prompt in the same cwd. The session never closes. |

The third is what reproduces a session the user started by hand and then ran something in.

**`-ilc`, not `-lc`.** agterm's own docs suggest `zsh -lc '…'` as the PATH wrapper, which is not enough
when agterm itself was launched from the GUI: a login-but-non-interactive shell never sources `.zshrc`,
and `.zshrc` is where `~/.local/bin` and the like get prepended. Measured on a normally-launched agterm
(`ps -Ewww`): `PATH=/usr/bin:/bin:/usr/sbin:/sbin`, nothing else, and `launchctl getenv PATH` empty.
Under that env, `zsh -lc 'whence -w claude'` answers `claude: none` while `zsh -ilc` answers
`claude: function`. The `-i` also picks up the user's own shell *functions*, which is usually the point —
a wrapper function is where their real default flags live, so going through it is what makes the spawned
session identical to a hand-started one rather than merely similar.

**`--no-select` is free.** It creates the session without stealing focus, and — verified, not assumed —
the session is still `realized: true` immediately, pty and all. There is no trade-off to weigh.

**A `--command` program can drive agterm about its own tab without a shell wrapper.** Measured on
2026-10-15: the program ran with `AGTERM_SESSION_ID` set to its own session and with
`PATH=/usr/bin:/bin:/usr/sbin:/sbin` plus the app bundle's `Contents/MacOS`, so a bare `agtermctl`
resolves even though nothing from `.zshrc` is there. A program that runs `agtermctl session close
--target "$AGTERM_SESSION_ID"` on itself is killed before `agtermctl` returns, so nothing after
that line runs and its exit status is never seen. That close is the last thing such a program
can do. A `--no-select` session running the real script with a stub binary first on `PATH` tests
this path without stealing focus.

**`ok: true` is not "it is running".** `session new` reports success for a session that exists in
agterm's *model*; libghostty refuses to create a surface while the display is asleep, and an unrealized
session never runs its `--command` at all. So an unattended creator must poll `tree --json` for that
id's `realized` flag and close the node if it stays false, or it accumulates one dead row per attempt.
Keep the `result.id` from the `--json` answer — without it the session cannot be checked or cleaned up.

**A `--command` session is remembered.** The command persists as `SessionSnapshot.initialCommand` and
re-runs on restore when *Restore running commands on restart* is on. App-global `restore clear`
deliberately does **not** clear it — that only wipes *captured foreground* commands. Fine when you want
the session to come back as itself; use the per-session `session restore` override when you do not.

**Find a `--command` tab by what its argv says, not by what launched it.** A session's `foreground`
in `tree --json` is the argv of the process in front right now, so a command that execs into another
program leaves the launching script and its arguments out of it. Measured 2026-09-24 against a
version of `attach.sh` that exec'd into ssh: a tab opened with `--command
"<path>/attach.sh <project>"` reported `['ssh', '-t', '<user>@<host>', '<remote command>']`, with the
project only as a word inside that last argument. A script that stays in front of its own child
reports itself instead — `attach.sh` loops over ssh rather than exec'ing into it, so the same tab now
names the script and its project as two separate arguments. A matcher meets both shapes, so flatten
the argv to words and look for the marker among them; testing membership in the argument list misses
the exec'd form entirely.

## Window commands, and the floor that defeats a sidebar-only capture

`agtermctl window <new|list|select|close|rename|delete|resize|move|zoom|fullscreen|minimize>`
manages the OS windows themselves — `resize --width W --height H`, `move`, and
`zoom` (a maximize toggle) are enough to stage a window for a screenshot and put
it back. `window list --json` reports `geometry`, `zoomed`, `sidebarVisible` and
the id, so the prior state is readable before changing it.

**There is a hard minimum width of ~640pt.** A `resize --width 250` silently
lands at 640. That kills the obvious way to photograph the session sidebar as a
*window* (which would carry transparent rounded corners for free): at 640 the
pane beside it is still showing, and its content is a live conversation. Two
consequences:

- the sidebar has to be captured as a screen **region** and framed in
  post-processing, which gives a region crop a square ring outside it — see
  `macos-app-automation-and-capture.md`;
- `session scratch on` does **not** blank the pane for this purpose. It also
  forces the window wider (observed 1111pt), so it fights the resize as well.

Selecting a different session does not help either — every pane holds some
conversation. Assume the pane is unpublishable and crop it out.

### `tree --json` shows one window, and nothing in the answer says so

A bare `agtermctl tree --json` projects the **frontmost** window only. Its
`workspaces` array has an ordinary shape, just a short one, so on a single-window
setup it is indistinguishable from "every session on the machine" — which is
exactly how it gets mistaken for one. Enumerate instead:

```bash
agtermctl window list --json          # then, per open id:
agtermctl tree --json --window <id>
```

Filter `window list` on `open != false` first: closed windows are listed too, and
`tree --window <closed>` errors with "window not open", costing a failed
subprocess each.

The resulting bug is **permanent, not late**, which is what makes it worth
writing down. A caller that reads the frontmost window, finds a session missing
and intends to "ask again next time" never recovers — asking again resolves to
the same window, so the miss ends only when the *user* brings the other one
forward. Caught in tauri-dashboard 2026-09-02, where a session in a background
window would have been permanently invisible while a retry loop re-asked forever.
Anything genuinely per-window has the same shape: `idleMs` covers the projected
window, and each window has its own selected session.

### Selecting a session does not raise its window

Bringing an existing tab into view takes two commands, and they disagree on how
they take an id:

```bash
agtermctl session select --target <session-id>   # positional id: "Unexpected argument"
agtermctl window select <window-id>              # --target: "Unknown option"
```

The first makes the tab the selected one *inside its own window* and leaves that
window behind whatever is in front, so on its own it does nothing visible when
the tab sits in a background window. Measured on the Mac 2026-09-24: after
`session select --target`, `tree --window` showed the tab `active: true` while
`window list` still had its window `active: false`; `window select` fixed that.
The positional form of `session select` fails with a non-zero exit, so a caller
that ignores the exit code gets no tab, no error and no duplicate — nothing at all.

## The sidebar's status glyph comes from whatever wrote the OSC title

Nothing in agterm produces those marks. `displayName = customName ?? oscTitle ??
cwd basename`, so a row reading `✋ bga-assistant [70%]` is showing a title some
other program wrote — for this fleet, the dashboard's `terminal_title::sync`.
The red count badge beside it *is* agterm's own, and the two are easy to
conflate when reading a screenshot.

## A scratch overlay shows up in `surfaces`, and not in `overlay`

Every session node in `tree` carries an `overlay` boolean, and it is not the one
that answers whether a terminal is drawn over that session. Opening a scratch
overlay leaves it `false` and changes the `surfaces` array instead, so anything
reading `overlay` to decide "is something covering this session" answers no
while one is on screen.

Measured on agterm 0.25.0 (commit 94ab03f2) 2026-10-03, by toggling a scratch
overlay on one session and reading `agtermctl tree --json` either side of it:

| field | closed | scratch open |
|---|---|---|
| `overlay` | `false` | `false` |
| `scratch` | `false` | `true` |
| `surfaces` | one entry, `kind: "left"`, `visible: true` | `left` goes `visible: false`; a second entry appears, `kind: "scratch"`, `visible: true` |
| `paneOverlays` | absent | absent |

**Read the scratch surface's `visible`, never the entry's presence.** Closing the
overlay sets `visible: false` and leaves the entry in the array, because the
hidden scratch shell stays alive — `agtermctl help session scratch` says so in as
many words. A test on presence marks the session covered for the rest of its
life. The node's `scratch` boolean tracked the open state correctly here and is
equally usable; the surface's `visible` is the one that says what is on screen
rather than what exists. A second reading on the Mac the same day found a
session carrying `kind: "scratch"` with `visible: false` and `active: false`
while the node's own `scratch` was `false` — the stranded entry, with no overlay
anywhere on screen.

The non-scratch kinds are `left` and `right`: a split session carries both, so
`left` is not the only thing a `surfaces` array holds before a scratch opens.

What sets `overlay` is unmeasured. It stayed `false` throughout, and 0.25.0
exposes no overlay command at all — `agtermctl --help` lists tree, events,
workspace, session, surface, dashboard, window, quick, sidebar, notify, font,
keymap, config, theme, pick, restore and version, of which `session scratch` is
the only overlay-shaped one. `paneOverlays` never appears either, and with no way
to open a pane overlay its absence says nothing about how agterm spells it.

Two shapes worth having beside that, from the same reading. A session node's keys
are `active`, `commandWait`, `cwd`, `flagged`, `fontSize`, `foreground`,
`hasSplit`, `id`, `name`, `overlay`, `realized`, `scratch`, `scratchFontSize`,
`split`, `splitAxis`, `splitFocused`, `splitFontSize`, `splitForeground`,
`surfaces` and `title`, with `scratchFontSize` arriving once a scratch has been
opened. And the tree's top level is `app`, `idleMs`, `quickVisible`,
`sidebarMode`, `sidebarVisible`, `workspaceFilter` and `workspaces`, reached
under the `result.tree` envelope rather than at the document root.

Those lists are the 0.25.0 reading, and later builds add to them. On agterm 0.36.0
(commit 85a1aee5) on 2026-10-15 session nodes also carried `backedByZmx`, `context`,
`splitCwd`, `splitForegroundShell` and `splitRatio`, and the top level also held
`linkOpenMode`, `sidebarFlaggedLayout` and `sidebarWidth`. Read the live tree before relying on a key either list names or omits.

**A node's `title` and `foreground` belong to the session's primary pane, whichever
pane has focus.** agterm builds the node from the session's `oscTitle`, and the other
pane of a split reports through the `split*` keys. Two of them take turns:
`splitForegroundShell` (`"zsh"`) while the split sits at a prompt, `splitForeground` (an
argv) while it runs a program, and never both — measured 2026-10-15, hidden or shown. On
agterm 0.48.0 (measured 2026-12-23) the primary pane at a prompt likewise carries
`foregroundShell` and no `foreground` key (see the `/exit` note under typing a built-in
command). So a reader joining a session by its `title` must judge that pane's `foreground`,
or its `foregroundShell` when `foreground` is absent, never pick `foreground` or
`splitForeground` by `splitFocused`:
doing so reads the wrong pane exactly when focus sits on the split. A split's other
pane exists only once its `surfaces` entry of `kind: "right"` carries a `paneID`.
`hasSplit` alone does not say so: it stays true while a split is hidden and clears only
when the split closes, and on 2026-10-15 three of four hidden splits read `hasSplit: true`
with a `right` surface that had no `paneID`.

**`session close` ends every process in the session**, both panes of a split and a
hidden scratch included, and answers `ok` once it has; verified 2026-10-15 with a
throwaway `--command "sleep 600"` session, whose process was gone two seconds after
the close.

## `session context`: three things the Swift does not imply

Measured against a running 0.34.0 (commit `fe1948b9`) on 2026-10-04, while
teaching a dashboard to write each agent's task into the field. The verb arrived
in **0.26.0**; 0.25.0 answers `unexpected arguments: 'context'`, so a caller
gates on the version rather than probing, or it puts a refusal in its own log
once per start.

**The `--` terminator goes after every option, not before them.** The text is a
positional argument, so a context beginning with `-` is otherwise parsed as an
unknown flag and the command fails with `provide exactly one of a TEXT or
--clear`. The obvious fix is wrong in a way that looks right:

```bash
agtermctl session context -- "-text" --target "$SID"      # --target becomes positional:
                                                          #   "5 unexpected arguments"
agtermctl session context --target "$SID" --json -- "-text"   # works
```

**The 256-byte budget is enforced, not advisory.** An over-long value is refused
with `context must be at most 256 UTF-8 bytes` and the *previous* context stays
on screen — so a writer that fits its text in UTF-16 units is wrong twice over,
since 200 units of Cyrillic or emoji is up to 800 bytes. Two more refusals in the
same family: an empty text answers `context must not be empty (use --clear to
remove it)`, so a clear is only ever `--clear`; and agterm stores the **trimmed**
value, so a fitted string ending in a space never equals its own read-back and a
writer comparing the two rewrites it forever.

**Read it back from the tree node's `context`**, absent when unset. On a session
attached from another Mac that key is the *effective* value — a local override
else the origin's mirrored one — so it can hold a value this caller never wrote.
A repeat of an identical write answers `ok:true` rather than erroring, and emits
no `tree.changed`.

Writing to a session that is **not** the active one does not move the selection,
which is what makes it safe to label every session on a tick.

### Where it renders, which is less than the API suggests

One composition site, two bars (the title bar and the terminal-zoom bar), and
**only for the window's active session** — there is no sidebar row and no
tooltip. `TitlebarComposition.compose` then puts it in a different slot per
toolbar mode, and the two look nothing alike:

| Mode | Slot | How it reads |
| --- | --- | --- |
| `compact` (the default — `toolbarMode` nil) | `tail`, same line as the name after a ` · ` | `.fontWeight(.semibold)`, full-strength chrome text: **identical to the session name** |
| `normal` | `subtitle`, a second line | `.font(.caption)` at `opacity(0.6)`, and it **replaces** the cwd/OSC detail (`parts.context ?? parts.detail`) |

So on the default setting a written context is indistinguishable from the name
beside it. The user-side lever is **Settings ▸ Appearance ▸ Toolbar** (not
Interface), which applies live — `setToolbarMode` runs `persistAndApply()` — and
is not reachable from the control API or from a plain `defaults write`, since the
value lives in agterm's own settings struct and a running app rewrites it.

## `session info`, the sidebar line under a session's row

Measured against 0.40.0 on 2026-11-03, while having a dashboard show each session's running dev
server. Unlike `session context` it **does** render in the sidebar, as a line under the row, for
every session rather than only the active one. Runtime-only (gone after a relaunch), 512 UTF-8
bytes, one line, read back as `info` (with `infoMarkdown` and `infoHideAfter`) on the `tree --json`
node.

- **The `--` rule is the same as `context`'s**: options, then `--`, then the text.
- **`--markdown` takes inline markup plus two attributes**, `^[text](color: "NAME")` and
  `^[text](dim: true)` (`SessionInfoMarkup.swift`, read 2026-11-30). A colour is a **name from
  agterm's tint palette only** (red, orange, yellow, green, blue, purple, gray, teal, pink, brown,
  indigo, mint), never `#rrggbb`, which row tints accept and info lines do not. An unknown name,
  a line break, a control character or an unquoted attribute value refuses the whole write, so
  one bad span blanks the line rather than degrading.
- **`--hide-after SECONDS` makes the line expire unless rewritten**, so a writer that dies leaves
  nothing claiming a stale fact. Rewrite on a tick shorter than the expiry.
- **An unknown `--target` answers `{"ok":false,"error":"no such session: <id>"}`**, which is
  knowledge that the session closed, distinct from a failure to reach agterm.
- **The line starts under the status glyph, not under the name, and there is no indent option.**
  Leading whitespace is kept, but it renders at different widths: at 2× scale four ASCII spaces,
  and a run of no-break spaces, both moved the text 26 px, short of the 44 px to the name; two em spaces
  moved it 46 px; **three figure spaces (U+2007) moved it exactly 44 px**, onto the name's first
  pixel.

### Overlays a chord opens

- **`session overlay open` refuses while the session already holds an overlay**, shown or hidden
  (`overlay hidden` for the second), so a chord that opens a page must toggle on a second press:
  check the `tree --json` node's `htmlOverlays`, and call `session overlay toggle` when it is
  non-empty.
- **A `--url` page runs no JavaScript unless `--js` is passed**, which a dev server's app needs.
- **`agtermctl notify` adds an unread badge to the session, summed onto its workspace**, one per
  call, so a chord reporting a refusal that way grows a badge on every press.
  `session hud open --hide-after N` shows the same message in a panel over the session that
  closes by itself and leaves no badge.

### A page in an overlay can signal an agent through its title

Measured against 0.40.0 on 2026-11-03. A URL page has no bridge, so it cannot call the control API, but
`tree --json` reports each page's live `document.title` as `htmlOverlays[].title`. A button running
`document.title = "<marker>"` is therefore a signal an agent can wait on with read-only `window list` and
`tree --json --window <id>` calls, with no write to the live socket and no server of its own. A reload
puts the page's own `<title>` back, so the same read also confirms that the page reloaded. It needs a
page opened with `--js`, which every link agterm opens has; in a browser the marker reaches nobody.

## Typing a built-in command into Claude Code: `session text` and `session type`

Measured against 0.40.0 on 2026-11-09, building a dashboard route that types `/clear` or `/exit`
into a session's Claude Code composer and presses Enter only once the composer reads it back.

- **`session text` is plain text, with no styling option.** `--pane primary` picks the pane the
  session's title belongs to and `--json` wraps the screen as `result.text`. Claude Code's faint
  placeholder can't be told from typed text this way. A finished session's composer showed an empty
  `❯` and no placeholder in ten sessions read, so treating any composer text as a draft refuses
  nothing real.
- **A session started with a name has the name drawn inside the composer's top rule**:
  `──── tripit ──` rather than a row of `─` only. A parser that bounds the composer by "a row made
  only of `─`" finds no composer on these sessions. Bound it by a row that begins and ends with `─`.
- **`session type` takes `--` before the text**, as `context` and `info` do. An unknown `--target`
  answers `no such session: <id>` before anything is typed, which makes it a safe argv probe.
  Enter is the text `"\r"`, sent as its own call after the composer reads back the command.
  A trailing newline in the text itself is not a substitute: agterm 0.48.0 presses that Return 10 ms after the text
  (`KeystrokeSegments.submitGap`), and on 2026-12-20 a 250-character prompt typed that way into Claude Code stayed in
  the composer unsubmitted. The composer-read-then-Return order
  is `readBack()` in `skills/memo/memos_panel.py`.
- **Typing `/exit` ends the agent and leaves the tab.** A session started as
  `zsh -ilc 'claude; exec zsh -i'` drops to the `exec`'d shell. On agterm 0.48.0 (measured 2026-12-23)
  the `tree` node then carries **no `foreground` key at all** and reports `"foregroundShell": "zsh"`
  instead, the primary pane's counterpart of the split's `splitForegroundShell`; a reader that requires
  `foreground` to be present before judging the occupant reads the dead tab as still running its agent.
  Older builds were seen reporting `foreground: ["-zsh", "-i"]` there. A session whose pane command
  is `claude` itself keeps an exited pane on screen instead, with `foreground: null`. To end the tab too, wait for either,
  then `session close`.

## `session tint`: a coloured sidebar row, read back from `tree`

`agtermctl session tint <colour|#rrggbb|clear> [--on icon|name|icon,name] --target <id>`
colours a session's sidebar row. It first shipped in 0.39.0; 0.38 and older refuse the verb. The named colours are
red, orange, yellow, green, blue, purple and gray; 0.41.0 added teal, pink, brown, indigo, mint and any `#rrggbb`
hex. Each session node of `tree --json` reports the current value as `tint` (a palette name, or a hex as lowercase
`#rrggbb`) and `tintOn` (an array of `"icon"` and `"name"`, unaffected by whether the colour is a name or a hex). Hex
input is case-insensitive with the `#` optional and needs exactly six digits, so `#abc` is refused; a hex is fixed
sRGB and does not follow light and dark mode the way a name does. An untinted session omits both keys rather
than carrying `null`, so a writer can compare before writing. The tint persists across an agterm relaunch, so a
writer that owns it has to clear it too, not only set it. `--on` omitted keeps the current placement, else
`icon`, and agterm refuses a placement beside `clear`. Measured on 0.44.1 against a throwaway session (2026-11-25):
the five 0.41.0 names are accepted, `1E90FF` reads back as `#1e90ff`, `#abc` is refused, a first tint with no
`--on` reads `"tintOn": ["icon"]`, and after `--on name` a later tint without `--on` keeps `["name"]`. Three
claims are read from agterm's source (`SidebarTint.swift`) and not observed: that a hex ignores light and dark
mode, that `tintOn` is the same for a name and a hex, and that the five names and hex arrived in 0.41.0 rather
than earlier.
Measured on 0.40.0: remote tabs, which the dashboard tints from its `tab_tints` setting, read `"tint": "gray",
"tintOn": ["icon", "name"]`.

A writer that compares before writing logs nothing when another process already set the same tint, so its silence
does not show that it works. To prove it can write, `session tint clear --target <id>` one row and watch the writer
put it back.

## The per-window snapshot file is rewritten when a session is added

`~/Library/Application Support/agterm/windows/<window-id>.json` is saved on more than a selection change: adding a
session to the window rewrites it too, a `--no-select` background session included, and the new session's id is in
the saved file. Measured on 0.40.0, 2026-11-23: after `agtermctl session new --cwd <dir> --no-select`, the window's
file was rewritten within 0.4–3 s and held the new id once; with nothing happening it went 20 s unwritten. So a
watcher on that directory learns of a new tab within a few seconds, with no polling of `tree`. The same save fires on
renames, reorders and selection changes, so compare the set of session ids across writes to tell an addition apart
rather than reacting to every write.

## Workspaces belong to a window, and a closed tab leaves a dated record

`session new` places a session with either `--workspace <id|prefix|active>` or `--workspace-name <name>`,
never both. Both resolve inside **one window's** workspaces, the one `--window` names or the frontmost, so a
workspace id from another window is not found even while that window is open. Remembering where a session
lived therefore takes the window id as well as the workspace, and the name is what survives the workspace
being deleted. `--workspace-name <n> --create-workspace` reuses a workspace of that name or creates one, and a
blank name is refused. Read in agterm's `ControlServer+SessionActions.swift`, 2026-10-20.

When the question is *when* a tab went away, agterm keeps the answer: `~/Library/Application Support/agterm/recent-closed.json`
(the source of Reopen Last Closed Item) lists closed sessions newest first, each with `closedAt`, its title
at close, its `initialCommand` and its workspace. `closedAt` counts seconds from 2001-01-01 UTC, so add
978307200 to get Unix time. No log carries this. A tab that closed itself and one the user closed look the
same here, but the title at close usually says which: a remote tab that dropped back to the far machine's
console title, rather than its session's, had exited on its own.

## agtermctl ignores `AGTERM_SOCKET`; pass `--socket` from a script that may run in another instance

Append `${AGTERM_SOCKET:+--socket "$AGTERM_SOCKET"}` to every agtermctl call a script makes from inside a pane,
or the call can reach a different agterm instance from the one the pane belongs to. A script agterm launches
outside any pane (a keymap or palette command, a `hooks.conf` line) has no `AGTERM_SOCKET` of its own and gets
its instance's socket as `AGT_SOCKET` instead, so it passes `--socket "$AGT_SOCKET"`. Whatever `AGTERM_SOCKET`
such a child holds was inherited from wherever the app was launched, which for a dev build started from a pane
is the other instance's socket.

agterm sets `AGTERM_SOCKET` in each pane to the socket its own instance binds, but agtermctl resolves the
socket from `--socket`, then `$AGTERM_STATE_DIR/agterm.sock`, then
`~/Library/Application Support/agterm/agterm.sock`, and never consults `AGTERM_SOCKET`
(`BasicOptions.socketPath` in the agterm repo's `agtermctlKit/Commands.swift`). Measured on 0.40.0:
`AGTERM_SOCKET=/nonexistent/agterm.sock agtermctl tree --json` exits 0 against the default instance, while
the same path passed as `--socket` exits 1. The instance that pays is a second one: finding the default
path held, it points its panes' `AGTERM_SOCKET` at a suffixed path (`ControlServer.resolvedSocketPath`),
and a bare agtermctl call from there addresses the first instance with the second one's session ids.

Put `--socket` and `--target` after the full subcommand path. The options belong to the leaf subcommand,
so `agtermctl session --target X split command …` fails with `Unknown option '--target'`. The repo's
pane callers that do this are `agterm_tab` in `remote-session/mac/attach.sh` and the overlay calls in
`scripts/review_picker.py`. The keymap-launched callers, `agtermctl()` in `remote-session/mac/pick-session.py`
and `skills/memo/memos_panel.py`, pass `AGT_SOCKET` through `agtermctl_argv` in `skills/shared/agterm_ctl.py`.

## A page's `agterm.request` takes the socket's argument names, which are not the CLI's flags

A `--js` page calls `agterm.request(cmd, {target, args})`, and `args` holds the field names of `ControlArgs` in the
agterm repo's `agtermCore/Sources/agtermCore/ControlProtocol.swift`. That struct has no custom `CodingKeys`, so the
JSON keys are its Swift property names, and several differ from the agtermctl flag that fills them:
`--markdown FILE` is `markdownFile`, `--hide-after` is `hideAfter`, and an overlay's program is `command`. A
companion page is its own command, `session.companion.page`, not `session.overlay.open` with a flag. The split
subcommands split the same way: `session split close` is its own command, `session.split.close`, while
`session split on|off` is `session.split` with the word in `mode`. To find the
name for any flag, read the `makeRequest()` of the matching command under `agtermCore/Sources/agtermctlKit/`, which
builds the `ControlArgs` from its options.

A page's requests are carried out only while it sits in its overlay slot. Once it has left the slot,
`HtmlOverlayRegistry.dispatchLocal` answers every request from it with `page closed` and does nothing, so a page
that closes its own overlay has to send and await every other request first, and make the close its last request.
Closing a split also removes the right pane's overlay (`AppStore.closeSplit`), so a page in that pane that closes
the split has no overlay left to close. Seen 2026-12-20: the memos page sent `session.overlay.close` before
`session.split.close`, the overlay closed, the split request was refused, and the right split stayed open.
The order that works is `closePage()` in `skills/memo/memos_panel.py`.

What each place a page can sit gives, as of 0.48.0:

- **Sidebar panel** (`sidebar panel open --html`): docked at the bottom of the window's sidebar at the sidebar's
  width, capped at 40% of its height, and it never takes the keyboard. A command that names no session acts on the
  window's selected session.
- **Pane overlay** (`session overlay open --html FILE --js --chromeless --pane right --target S`): the full height
  of one split pane, with the other pane left live. It errors `pane not visible` for a pane that is not rendered, so
  a session with no split is split first (`session split on --axis vertical`); a non-split session accepts only
  `--pane left`. The tree reports it in the session's `htmlOverlays`, with `pane` and `file`.
- **Page companion** (`session.companion.page`): a new row under the session in the sidebar, which reads to a user
  as "it creates new sessions". Measured 2026-12-19: asked to show a memo's text, the user wanted it expanded inside
  the page they were already in.

## Moving a session under another: companions from the control socket

Read in agterm's source and docs (0.48.0, 2026-12-23), not yet run against a live agterm:

- `agtermctl session move --parent P --target C [--index N] --window W` moves `C` under the top-level session
  `P` as a companion. A companion moving between parents works from 0.43.0; a *top-level* session moving under
  another needs 0.44.0, and it brings its own companions along. An app older than the wire command answers
  `the running app is too old for companion moves`.
- `agtermctl session move --top-level --target C [WORKSPACE | --after X | --before X]` makes a companion
  top-level again, after its former group when no placement is given.
- `--parent` takes one session; parent and companion must be in the same window, and a companion of a companion is
  not possible (naming a companion as the parent of `session new --parent` makes a sibling).
- `tree --json` reports `parent` (the parent's session id) on a companion only, and a top-level session's
  remote listing carries `companions` as `[{id, name}]`.
- `session close --expect-companions` (0.47.0) exists for a close that must not take companions by surprise.
