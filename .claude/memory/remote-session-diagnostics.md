---
name: remote-session-diagnostics
description: "\"my remote session didn't connect\" means the tmux feature in claude/remote-session, not Claude Code's Remote Control — and the four commands that read its live state"
metadata:
  type: project
---

A "remote session" in this repo is `claude/remote-session/`: the Windows machine's Claude session held
in a WSL tmux server, opened from the Mac with **cmd+shift+r** in agterm. Its own README is the
reference; this file is how to find out what is actually happening right now, which the README does
not cover.

It is **not** Claude Code's Remote Control, and not a claude.ai cloud session. Those are separately
disabled by `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` on both machines — see
[[essential-traffic-hides-gated-commands]] — so diagnosing a complaint as that one is almost always
diagnosing the wrong feature. Ask which they mean before spending a probe on either.

## Reading the live state

Take the coordinates from the config rather than hardcoding them; it is transcrypt-encrypted and its
keys are the ssh host and user, the distro, the projects root and the path to `claude.exe`:

```sh
cd claude/remote-session && . ./lib.sh && remote_session_load_config ./config.secret.env
```

Four commands answered every question in the 2026-09-22 diagnosis:

- `curl -s http://127.0.0.1:9077/api/agents` — whether a session for that project exists on the
  Windows device at all, with its status and label. Remote rows are namespaced (`CHROME/<project>`);
  the `peer` skill's "Find the session" step has what the fields are worth.
- `ssh "$REMOTE_USER@$REMOTE_HOST" "wsl -d $WSL_DISTRO -- tmux ls"` — the attachable sessions, and
  **when each was created**. That timestamp is what separates "the attach joined something already
  running" from "the attach created it", which no other source answers.
- `ssh … "wsl -d $WSL_DISTRO -- tmux capture-pane -p -t =<session>:"` — what is on that session's
  screen. The target `=<session>:` is the exact match with a window part. The `=name` form the scripts use
  for `has-session` is rejected by `capture-pane` as `can't find pane`, which reads as a dead
  session, and `display-message -p -t` prints an empty value for it and exits 0, so a
  `#{pane_dead}` test silently decides the pane is alive. A bare name works but matches by prefix
  when the exact session is absent, so `cc-proj` can answer with `cc-proj-docs`'s screen.
  `remote_session_clear_dead` in `lib.sh` uses `=<session>:` for both.
- The Windows box's conversation files, under that profile's `.claude/projects/`, in a directory
  named from the project's full path with separators flattened (`D--projects-<name>`). Listing it by
  mtime shows whether a conversation existed before the session started, and whether a second one
  now exists beside it.

Everything above is read-only. Killing or restarting a remote session ends a live agent's turn, so
it is the user's call, not a diagnostic step.

## "It didn't connect" is two different complaints

The tmux session and the conversation inside it are separate things, and the phrase fits either:

- **No tmux session was joined.** Only a session inside the holder's server is attachable. A Claude
  started some other way owns its own pty and cannot be joined by anything; the picker omits it
  rather than offering what it cannot do. `_holder`'s own creation time bounds this — sessions do
  not survive the holder, so nothing older than that row can still exist.
- **The tmux session was fine and the conversation was new.** This is the one that misleads, because
  the attach genuinely worked and the screen is genuinely empty.

The second was a real defect, found and fixed 2026-09-22: `cc-session.sh` launched `claude.exe`
bare, while `start-here.sh` — the Windows machine's `claude` function — resumed with `--continue`.
So the same project came back to its old conversation when opened on Windows and started a blank one
when opened from the Mac. Both now build the command through `remote_session_resume_command` in
`lib.sh`. Worth knowing the shape rather than the incident: two entry points to one feature, one of
them quietly doing less.

## A version skew between the two checkouts reads as a usage error, or as nothing

Both machines run the same scripts out of their own checkout of this repo, so the halves can be at
different commits, and the interface between them has changed under that. `cc-session.sh` takes a
second argument since 2026-09-22 — the machine whose keyboard the person is at — and refuses
without it, so a Mac whose checkout predates that pushes one argument and gets the usage line back.
Under the attach's terminal the Windows sshd reports that usage exit as 0, so in agterm the tab
closes in the same instant and the line is gone with it. The third word, `start` or `resume`, added
2026-10-20, is optional for that reason and defaults to `start`, so a Mac from before it still
attaches, only without the clean-exit marker being honoured on its reconnects.

Nothing in that message says "your checkout is behind", which is why it belongs here. Before
reading an attach failure as a broken feature, compare what each side is running:

```sh
git log --oneline -1 -- claude/remote-session
ssh "$REMOTE_USER@$REMOTE_HOST" "wsl -d $WSL_DISTRO -- git -C $REPO_WSL_PATH log --oneline -1 -- claude/remote-session"
```

Pull on whichever is behind; the repair is the same whichever direction the skew runs in.

Not every change between the halves fails that loudly. Since 2026-09-24 a remote tab's title is
split across the machines: the Mac's picker stopped naming the tab and opens it in `/`, and the
Windows side's `lib.sh` (`remote_session_attach`) turns on tmux's `set-titles` so the dashboard's
status reaches every attached terminal. A skew there raises no error. The remote tab just shows no
status: it stays on `⇄ <project>` when the Mac is behind, and has neither status nor badge when
Windows is behind. Compare the two checkouts before debugging a title, too.

## Restarting a session's claude.exe keeps its conversation only on a clean exit

A running session never picks up a later change to `settings.json`'s `env` block, so a fix there
needs a fresh `claude.exe` in that pane (see `claude/learnings/terminal-mouse-reporting-vs-selection.md`).
Restart it with `/exit` typed inside the session, from either terminal. The pane's command is built
by `remote_session_resume_command` in `lib.sh` as `claude --continue … || claude …`, so the two
ways out are not equivalent:

- **A zero exit** skips the `||` branch, and the pane closes with it. The next
  attach recreates the session with `--continue`, and the conversation resumes.
- **A non-zero exit** — the process killed, over ssh or by the agent itself — runs the `||` branch and
  starts a fresh `claude` with no `--continue` in the same pane. The pane survives and the conversation
  does not.
- **A non-zero exit of that fresh `claude` too** leaves the pane held dead, with its last output
  readable (`remote_session_create` in `lib.sh` sets `remain-on-exit on` on that pane alone). The
  next attach, from either machine, prints that output, kills the session and starts a new one.

An agent cannot take the clean route for itself: no tool ends its own session, and killing its own
process is the non-zero case. Ask the user to type `/exit`.

## A session whose wheel walks the prompt history has dropped its mouse mode

When one remote tab's wheel walks Claude's prompt history while the other tabs scroll the transcript,
read every pane's mouse request at once:

```sh
tmux list-panes -a -F '#{session_name} any=#{mouse_any_flag} std=#{mouse_standard_flag} sgr=#{mouse_sgr_flag} alt=#{alternate_on}'
```

A healthy session reads `any=1 std=1 sgr=1 alt=1`, the scroll mode
`CLAUDE_CODE_DISABLE_MOUSE_CLICKS` gives. On 2026-12-22, `cc-shepherd` read `0 0 0 alt=0` while its
Claude sat idle at the prompt: no mouse request and the primary screen. Its `claude.exe --continue`
had run since 2026-12-10, longer than any other session. Why it dropped the mode is not identified.
A settings change it never picked up is the other cause with this signature;
`claude/learnings/terminal-mouse-reporting-vs-selection.md` says how to tell the two apart.

Restart that one session to fix it: type `/exit` in it, the clean exit described under
*Restarting a session's claude.exe keeps its conversation only on a clean exit*, and the next attach
recreates it with `--continue`. On 2026-12-22 the agterm session restarted it by killing and
recreating the tmux session with `--continue` instead, and the pane read `any=1 std=1 sgr=1 alt=1`
again.

`cc-session.sh` has had no `restart` mode since 2026-12-23. Both of its branches, the whole-server
restart and the single-session one, were built on the 2026-11-20 "stall", which was the 1x1 window
size, so the user had them removed. A forced single-session restart was considered and deferred
until a second session drops its mouse mode; until then `/exit` is the fix.
