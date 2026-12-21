---
name: memo
description: Capture an off-task idea to the project's memo backlog, or list and act on existing memos
allowed-tools: Read, Edit, Bash(git rev-parse:*), Bash(python ~/.claude/skills/memo/memos.py:*), PowerShell, Skill
---

# Memo

Park a stray idea now so it isn't lost — without derailing the current task — or review the backlog and pick something up.

A memo is lighter than a GitHub issue: a half-formed thought worth keeping, not a tracked unit of work. The backlog lives in `.claude/memos/`, one file per memo, committed with the project. The backlog never surfaces on its own — asking for the list is what `/memo` with no arguments is for.

## Context
- Repo root: !`git rev-parse --show-toplevel 2>/dev/null || pwd`
- Open memos: !`python ~/.claude/skills/memo/memos.py count`

## Arguments

`$ARGUMENTS` holds the memo text. It may be empty.

## Storage

One memo is one file, so a memo is as long as the idea needs:

```
<Repo root>/.claude/memos/<slug>.md                 an open memo
<Repo root>/.claude/memos/done/<date>-<slug>.md     one that has been addressed
```

Open versus done is **which directory the file sits in** — there is no status marker to read or flip. Each file is a frontmatter block carrying `created:` and optionally `platform:`, `detail:` and `needs:`, an `# H1` title, and an optional body:

```markdown
---
created: 2026-09-12 05:17:22
platform: windows
---

# Improve memos by storing in separate files

Body prose, as long as it needs to be.
```

The `memos.py` helper owns the timestamp, the slug, the title derivation and the rendered listing — you hand-format none of them. An open memo's frontmatter carries its sort key rather than its filename, so adding a future ordering (priority, area) is a new field instead of renaming every file.

**Closing prefixes the close date onto the name**, and that is the one place the sort-key-in-frontmatter rule is deliberately inverted. Done memos are never deleted and no command lists them — `list` and `show` both resolve against the open backlog — so their only reader is a file browser, `ls` or `git status`, and a name is the only thing those sort by. The date is stored there and nowhere else, so no field can disagree with it. `reopen` needs no rule to strip the prefix: the slug is re-derived from the title, which is where every name comes from.

**`platform:` is optional and names the box that can act on the memo** — `macos` or `windows`. Its absence means either machine, which is what nearly every memo is, and an unbound memo writes the same bytes it did before the field existed. It **marks and never filters**: a bound memo keeps its place in the listing, keeps its number, and is closed the same way, so nothing can desync. A platform is not a host — the day a second mac exists, `macos` means either of them, and the fix is a separate `host:` field rather than a second meaning for this one.

**Every command here refuses in a repo that has not adopted this layout**, naming the version and pointing at `/adopt`. That layout is a convention the dotfiles repo defines and versions, so a repo below the newest version affecting `memo` is one where every command would be wrong in both directions: a listing reports an empty backlog while the old file holds items, and an `add` writes a memo beside it and leaves the migration half done. Run `/adopt` in that repo and re-run the command — in a repo already in the right shape it records the version in seconds and changes nothing. A refusal is never something to work around by writing the file by hand.

**Where no version can be asked — a clone of someone else's project, an exempt repo, a directory outside git — every command refuses instead when a `.claude/memos.md` is there**, because this tool reads only the directory and would otherwise report an empty backlog over a file holding items. Nothing will ever split that file, so read it and append to it by hand, matching its existing format.

**The one exception is a repo this session does not own.** `/adopt` is run by the session that owns a repo, so a capture about *another* repo has nowhere to go, and refusing there drops the observation instead of deferring it. Append it by hand in that repo's existing format, matching the surrounding shape and ordering exactly, and say that is what you did. Version 001's Path A splits every checklist item out of `memos.md`, so the line migrates with the rest whenever `/adopt` reaches that repo — provided it is committed by then. An uncommitted line is split from the file on disk while nothing afterwards can read any but a committed revision, so route it to the owning session for a commit, as the `peer` skill describes, rather than leaving it dirty. In a repo this session owns, the refusal stands: run `/adopt`.

**`detail: ready` marks a memo a session can implement without asking.** Its absence means an idea, which is what every memo is at capture: capture never rates. Only the `/refine` interview sets it, through `memos.py ready`, which refuses a memo whose body has no `## Verification` section or still has an `## Open questions` one. A ready memo keeps its original text at the top, with the sections `/refine` writes below it, as its SKILL.md lists under "The memo file as the interview builds it". **`needs: user`** on a ready memo says carrying it out needs the user present (a screenshot, a credential, a window that must open); an unattended run skips such a memo without judging it again. Both render as `[ready]` and `[needs user]` tags beside the platform tag, and like it they mark and never filter. `memos.py unready` takes the ready mark off and leaves `needs:` alone.

## Process

### If `$ARGUMENTS` is non-empty — record a memo

1. **Write the title yourself.** Run `python ~/.claude/skills/memo/memos.py add --title "<short title>" "<the rest of the idea>"`. The title is the one line that shows up in every listing, so make it a sentence that names the thing and the change — "Quote values when host-publish renders the per-host .env", not "quoting bug". Put everything else in the body argument; it is preserved verbatim, newlines and all.
   - Without `--title` the helper derives one from the first sentence. That is the fallback for the model-free `memo <text>` shell command, not for you — you have read the idea and can title it better.
   - On Windows keep the whole `memos.py add` command under about 6,500 characters. For a longer one, add the memo with a one-line body, then write the full text into the file `memos.py path <n>` names, below the title — the Editing section's route, used at capture. Past Git Bash's own limit, which sits somewhat higher, a command is cut short, and the error it usually gives, ``unexpected EOF while looking for matching``, names a quote rather than the length. A command only just past that limit can instead run, save the memo, and then fail with an error unrelated to it, such as `Is a directory`; the output then shows the saved memo's title and path, so read it before adding the memo again. `~/.claude/learnings/bash-portability.md` has the measurements, under its "A Bash tool command over about 7,700 characters is cut short" heading. The same file route clears the 32,767-character cap CreateProcess puts on any other way of passing the body, which Git Bash reports as `Argument list too long` and Python's `subprocess` as `WinError 206`.
   - Preserve the user's intent and scope. Don't expand a one-liner into a spec.
2. **Anchor on symbol names, never `file:NN`.** Name the method, the heading, the config key, the test — `the (leading, filling) = matchedExactly ? ... ternary in ResolvePreferringSchema`, not `AchievementMetadata.cs:494`. A memo is read weeks or months after it is written, by which time a line number points at unrelated code and reads as authoritative while being wrong. Measured: one memo carried five line numbers into the same file and all five were stale within a day, off by ~50 lines, invalidated by edits made in the session that wrote them. The global prose rule already bans line anchors; memos get them anyway because the number is on screen at the moment of writing.
3. **Add `--platform macos|windows` only when the memo's own body already says the work needs that box.** A codepage the other machine does not have, a PowerShell API, a toolchain installed on one side — the constraint has to be in the idea, not in where it happened to be captured. Most memos surface on whichever machine the user is at and are actionable on either, so the default is no flag: two of the first ten memos written under this field qualified, and two more *looked* machine-specific from the box they were captured on while being portable. When the whole memo is work only the other machine can do, the flag is the wrong tool — route it to the live session there instead (`~/.claude/skills/wrap-up/SKILL.md` has the rule, in the paragraph opening "Work only another machine can do is a routed ping"). The flag is for a memo that was going into the backlog anyway.
4. **File it in the repo whose code will do the work, not the one the idea came up in.** An idea that needs nothing from this repo — every change it names lives in a sibling project — goes to that project's live session (the `peer` skill) to capture there, with the full body, rather than into this backlog. Measured 2026-11-03: a dashboard-history memo sat in agterm's backlog for three weeks while every step it named (the history route, the session mapping, the trigger button) was tauri-dashboard work, and was moved only when the user asked why it lived there.
5. Confirm in a single line with the new open count (e.g. "Memo'd — 3 open."). **Do not** start working on the idea, switch tasks, or elaborate. The whole point is to offload it and keep going.

### If `$ARGUMENTS` is empty — review the backlog

1. **Show the backlog as a page.** If **Open memos** in Context starts with `0 open`, say there are none and stop. Otherwise run `python ~/.claude/skills/memo/memos.py page --pick` with `run_in_background`, and wait for it to exit. The page lists every open memo, numbered newest-first, with its age, a `[macos]` or `[windows]` tag where the work needs that box, the `[ready]` and `[needs user]` tags, and its body behind a ▸ button. Each row can be set to `start`, `refine` or `done`, one row at a time can hold `start`, and a row's ✎ takes a note.
2. **Act on how it exited:**
   - **Exit 0**: the user applied the page, and the helper has already carried the answer out. Each `done:` line is a memo it closed, with the `undo:` command under it. A `refine:` block names a memo to interview the user about: invoke the `refine` skill through the Skill tool with its `slug:` as the argument, followed by the block's `note:` text when there is one, and run each `refine:` block that way, in order, before any `start:` block. A `start:` block is a memo to begin now, printed in full with its `slug:`, which is step 4. What the user wrote on a row comes back in one of three forms: a `note:` line inside that memo's `start:` or `refine:` block, `note on the closed '<title>': <text>` for a row set to done, and `note on '<title>' (<slug>), left open: <text>` for a row left alone. Follow each as their instruction about that memo. A note on a row left open does not start it; where it reads as asking to begin, ask before you do. `nothing picked` means the page was applied untouched; say so in one line and stop.
   - **Exit 2**: the page was closed without applying. Say so in one line and stop.
   - **Exit 4**: this session is not inside agterm, so the page was published, and the printed line holds its `url`. Hand the URL over as a link, saying the user can press **Copy answer** and paste the result, or type a memo's number. Then stop and wait. A pasted answer goes back to the helper on standard input, as `python ~/.claude/skills/memo/memos.py page --answer -` with the pasted text in a heredoc, and its output reads as under **Exit 0**. A typed number is step 4.
   - **Exit 3** or **1**: no page could be shown, and its stderr says why. Report that in one line and show the listing instead, as step 3 describes.
   - **Exit 5**: the picker refused the spec the helper wrote, which is a defect in `memos.py`. Report its stderr as that defect and show the listing as for exit 1.
3. **The listing, for when there is no page.** Render it with `python ~/.claude/skills/memo/memos.py list` and present that output **verbatim, inside a fenced code block**: it is numbered newest-first and wrapped so each memo's title lines up under its first line, and the code block preserves that alignment. On macOS and Linux the helper finds the real terminal width itself, via `skills/shared/terminal_width.py`, so pass no `--width`.
   - **Windows only:** the helper cannot detect it there (a console is not a pty), so get the width from the **PowerShell tool** evaluating `$Host.UI.RawUI.WindowSize.Width` — that tool specifically, since `powershell.exe` from Bash reports the wrong console — subtract a 2-column gutter, and pass `--width <N>`. When `ToolSearch` surfaces no PowerShell tool the width is simply not available; run the plain command and accept the ~100 fallback rather than hunting for a substitute. Do not reach for `tput cols` from Git Bash: measured 2026-09-15, it answered 80 on a wider terminal and `$COLUMNS` was empty — the piped default wearing a plausible number, which is worse than no answer.
   - Two kinds of marker appear on a line, and they mean different things. A trailing ` …` means that memo has a body beyond its title — read it with `python ~/.claude/skills/memo/memos.py show <n>`, and don't paste bodies into the listing. Leading bracketed tags are its frontmatter marks: `[macos]` or `[windows]` means the work needs that box, `[ready]` that it has been refined, and `[needs user]` that carrying it out needs the user present. The listing still shows and numbers every memo normally, so a tag is information and never a reason to skip a line.
4. **A memo the user picks begins a new task**, whether it arrived as a `start:` block or as a number. For a number, read it first with `python ~/.claude/skills/memo/memos.py show <n>`, then take its slug from the file name `python ~/.claude/skills/memo/memos.py path <n>` prints, before any work: `show` prints no slug, and a memo captured while you work renumbers the list, so a `done <n>` run afterwards closes its neighbour. A number read off an earlier listing, whether typed from a published page or taken from the listing a skill's Context printed when the skill loaded, counts the rows as that listing drew them, so check that the title `show` prints is the one that listing showed. For a number typed from a published page, say the title `show` printed before any work, so the user can make that check: on Exit 4 the helper prints only the page's URL. **A memo tagged `[ready]` is a spec**: implement it as written without asking, and run its `## Verification` before closing it. Started by hand, a `[needs user]` memo asks nothing either; the tag is for unattended runs. Where a function the memo names was renamed or a file moved, follow it and add a line saying so under `## Implementation`. Where the code has changed in a way that reopens a decision under `## Decisions`, do not guess: run `python ~/.claude/skills/memo/memos.py unready <slug>`, write what changed under a new `## Open questions` section, leave the memo open, and tell the user that `/refine <slug>` will settle it. Do the work, then run `python ~/.claude/skills/memo/memos.py done <slug>` once it's genuinely done, which moves the file into `done/`. Close by the slug where you have one: a number indexes the listing as it stood when you read it, and closing or capturing a memo renumbers the rest. That prints an `undo:` line; `memos.py reopen <slug>` moves it back if it was closed too early. Closing several at once means naming them in **one** command (`done 2 4`), since separate calls land on memos you never named. **When the memo they pick is tagged for the other platform**, do whatever part of it is portable here and route the rest to the live session on that box per `~/.claude/memory/peer_messaging.md`, then leave it open unless the portable part was the whole memo.
5. Never offer to clear `done/`. Addressed memos stay there for good, dated and greppable, and there is no command to remove them — a backlog's record of what was decided is the cheapest thing in the repo to keep and the only thing in it that cannot be rebuilt.
6. If two memos capture the same idea, do the work once and **drop** the redundant one — `python ~/.claude/skills/memo/memos.py drop <n>` — rather than marking both done. A duplicate in `done/` reads like two separate pieces of work in the backlog's history. Drop only on a duplicate the user has confirmed; it deletes the file, and git is the only way back. Name the duplicate by its slug here, not by its number: closing the memo you kept has already renumbered the listing, `done` and `drop` cannot share one command, and this is the step that deletes.

### Editing a memo

To revise one in place, get its path with `python ~/.claude/skills/memo/memos.py path <n|slug>` and edit that file. Keep the `# H1` as the first line after the frontmatter; everything below it is free markdown. Binding or unbinding a memo happens here too — `--platform` writes only at capture, so adding or removing the `platform:` line in the frontmatter is how an existing memo gains or loses its tag. The `detail:` and `needs:` lines are the exception: never write them by hand, since `memos.py ready` is what checks a memo has earned them.

## The memos page beside a session (macOS, agterm)

`memos_panel.py` beside `memos.py` shows a session's open memos as a page over its right split pane, full height, with one icon at the right of each memo's first line. It is macOS only by the user's choice: `memos.py page` covers both machines, and agwinterm has no HTML overlays. One line in agterm's own config wires it, and it lives on this machine rather than in this repo:

```
# ~/.config/agterm/keymap.conf
command "Memos panel"  cmd+shift+m  /usr/bin/env python3 ~/.claude/skills/memo/memos_panel.py toggle
```

- **cmd+shift+m** closes the memos page over the session's right pane, or opens it there, splitting the session first or showing its hidden split. Closing the page puts the split back: one the toggle created is closed, one it showed is hidden, and one already showing stays.
- **The rows** are the backlog of the session's git root when the page opened. Toggle twice to read it again.
- **The icon** is Start (a play triangle) on a memo marked `[ready]` and Refine (a pencil) on any other, never both. It types the one-line start prompt or `/refine <slug>` into the session's left pane, and only when its foreground is `claude`, then presses Return once the composer shows the text; the page then closes and puts the split back as the toggle does. A composer that does not show the text within 2 s gets no Return, and the page says so and stays open. Otherwise a HUD says nothing was typed and the page stays open.
- **Clicking a title** expands the memo's body under its row, and clicking it again folds it.
- **In a remote-session tab** the rows are the backlog of the tab's project on the other machine, read over ssh when the page opens; a machine that cannot be reached, or a checkout there without the `memos` word, says so in the page. The icon types through the tab only while the status glyph the far session forwards into the tab's title says the agent is at its prompt.

The page file and split record per session, and `panel.log`, where a failed run writes its traceback beside a HUD on the session, are in `~/.local/state/agterm/memo-panel/`. `claude/tests/memos-panel.py` pins it against a stand-in `agtermctl`.

## Out of scope
- Don't promote a memo to a GitHub issue unless asked — memos are deliberately lighter. (When one matures, offering to file it is fine.)
- Don't reword or reprioritize existing memos unprompted.
- Don't add a field to the frontmatter that nothing reads yet. `created`, `platform`, `detail` and `needs` are the ones anything reads, and each was only added once its readers — `list`, `show`, `count` and the page — shipped in the same change. A field written but rendered nowhere is invisible to every listing and would be dropped by the first code that rewrites a memo file.
