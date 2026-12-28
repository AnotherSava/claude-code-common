# Shell Environment

Shell configuration across the user's environments. Use this to verify correct setup when running Claude Code in a new shell (e.g. WSL) or diagnosing missing functions/aliases.

## Shells and config files

| Shell | Config file |
|---|---|
| Git Bash (Windows) | `~/.bashrc` |
| WSL Ubuntu | `~/.bashrc` |
| macOS zsh | `~/.zshrc` (interactive). Put `export` lines that need to apply to non-interactive shells (cron, hooks) in `~/.zshenv` instead. |
| PowerShell 7 | `Documents/PowerShell/Microsoft.PowerShell_profile.ps1` |
| PowerShell 5 | `Documents/WindowsPowerShell/Microsoft.PowerShell_profile.ps1` |

## Bash functions (`~/.bashrc`)

All bash shells (Git Bash, WSL) should have these functions:

### `claude` — wrapper with auto-continue

```bash
claude() {
  export CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1
  if [[ "$1" == "--new" ]]; then
    shift
    command claude "$@"
  else
    command claude --continue "$@"
    if [[ $? -ne 0 ]]; then
      command claude "$@"
    fi
  fi
  [[ $? -eq 0 ]] && clear
}
```

- `claude` → resumes last conversation (`--continue`). Falls back to fresh session if none exists.
- `claude --new` → fresh conversation.
- Exports `CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1` so Claude's per-tick title writes (`⠐ Claude Code`) do not overwrite the title the dashboard puts on the tab (see `windows-terminal-title.md`). The wrapper writes no title of its own, because the dashboard owns it.
- Screen clears on success; preserved on error so the message is readable.
- **macOS:** drop the same function in `~/.zshrc` (zsh) or `~/.bash_profile` (bash). The export matters there as well: the dashboard writes the title to the tab's tty, and Claude's per-tick writes would otherwise overwrite it.
- **The Windows machine that runs the remote-session holder** is the exception: there Git Bash, Windows PowerShell 5.1 and PowerShell 7 each get the one-line `claude` that `claude/remote-session/windows/install-shells.ps1` writes, which hands off to `start-here.sh`, and the title switch-off travels inside the tmux pane's command. The installer does not touch WSL's `~/.bashrc`.

### `deploy` / `build` / `publish` / `cb` — project shortcuts

```bash
run_repo_script() { local rel="$1"; shift; local d="$PWD"; while [ "$d" != "/" ] && [ ! -f "$d/$rel" ]; do d="$(dirname "$d")"; done; if [ -f "$d/$rel" ]; then ( cd "$d" && bash "$rel" "$@" ); else echo "No $rel in this directory or any parent"; fi; }
deploy() { bash ~/.claude/skills/deploy/scripts/run.sh "$@"; }
build()  { run_repo_script scripts/build.sh "$@"; }
# Ship a project live — the counterpart to `deploy`, which only runs/installs it here.
# Kept separate so nothing publishes by accident.
publish() { run_repo_script scripts/publish.sh "$@"; }
# Re-copy the value Claude last put on the clipboard, for when something has overwritten it since.
# The script is regenerated on every copy, so it always holds the most recent one.
cb() { run_repo_script scripts/cb.sh "$@"; }
```

Use `! deploy`, `! build`, `! publish` or `! cb` inside Claude Code, or run directly in any terminal. `deploy` runs the deploy skill's `run.sh`, which walks up to the project's committed `config/deploy.env` and calls the target its `DEPLOY_TYPE` names, so a project needs no file of its own for it. The others delegate to `run_repo_script`, which walks up from the current directory to the repo's `scripts/<name>.sh` and runs it from the directory that holds it — so they work from any subdirectory. `run_repo_script` is generic: reuse it for any future repo shortcut. Each project carries whichever of `scripts/build.sh`, `scripts/publish.sh` and `scripts/cb.sh` it actually needs, each a thin wrapper delegating to the global script in the corresponding skill directory — and a project that publishes from CI deliberately has no `publish.sh` at all. All of them are gitignored via the global excludes file, where one narrow rule covers every repo, so nothing leaks into a shared project's committed `.gitignore`.

`cb` is the odd one out: its script is not written once at setup but **regenerated every time Claude puts a
value on the user's clipboard**, so `cb` always hands back the most recent one. It holds the command that
*retrieves* the value (normally a `doppler secrets get`), never the value itself — so no secret sits in
plaintext on disk and a rotation can't leave it serving a dead credential. See the doppler skill.

### `memo` — fast backlog access

```bash
memo() {
  local py="$HOME/.claude/skills/memo/memos.py"
  # memos.py sizes itself everywhere but Windows, where a console is not a pty — see Width below.
  case "$(uname -s)" in
    MINGW* | MSYS* | CYGWIN*) python "$py" page-or-add --width "${MEMO_WIDTH:-148}" "$@" ;;
    *) python "$py" page-or-add "$@" ;;
  esac
}
```

macOS reaches the same helper through `~/.local/bin/memo` rather than a shell function, and that script needs no width arm at all:

```sh
#!/bin/sh
exec python3 "$HOME/.claude/skills/memo/memos.py" page-or-add "$@"
```

`! memo` (or `memo` in any terminal) shows the open backlog, and `memo <text>` writes that text as a new memo file, deriving the title from its first sentence (no quotes needed). Inside agterm the backlog opens as a page over the session, with each memo's body behind a ▸ button, and the command ends when the page is closed. Anywhere else the listing prints at full width, followed by a tailnet link to the same page. The page is published before anything prints, so the command takes about a second and a half where the listing alone took a tenth (measured on the Windows box, 2026-11-14). This is the **model-free** path — the `/memo` skill is slower because it drives the model through tool calls, wasted effort for a plain look or an append. Reach for the skill when you want model help: titling an idea well on capture, or a page whose rows can be set to start, refine or done.

**The wrappers add and show, and nothing else; every other subcommand goes through the `/memo` skill.** Each one hands its arguments unread to `memos.py page-or-add`, which shows the backlog when given nothing and files everything it is given as one memo, so how a typed `memo` is read is decided in the script, once, and the three wrappers cannot disagree about it. `memo done 1` therefore creates a memo *titled* "done 1" rather than closing memo 1. Nothing routes on the first word: memos are written as imperatives, so `add`, `done`, `list`, `show` and `count` are all plausible openers for a real memo, and a guard on `add` alone files `memo add participants to trips` as "participants to trips". The mistake is at least visible — `add` echoes the stored title and the new count, so a junk entry shows up the moment it is made.

**Flags forward for free, and only from the front.** `page-or-add` takes the wrapper's own leading `--width N` and hands the rest to `add` unchanged, so `memo --platform windows the thing that only works there` works without touching the function. `_take_flag` reads only the opening run of `--flag value` pairs, which is what keeps a flag word occurring later in a memo's own prose — `memo use --title to name a thing` — from being eaten along with the word after it. Lead with the flags; anything after the first non-flag argument is memo text.

**Width.** Pass nothing on macOS, Linux and WSL: `memos.py` asks `skills/shared/terminal_width.py`, which walks up the process chain to the Claude Code process and reads that tty's winsize. Neither `tput cols` nor `$COLUMNS` can answer from a captured shell — both return their own defaults, 80 and 0, with no error — which is why the wrapper used to carry a pinned number instead.

**Windows still needs one, and the pin has to sit inside the function.** A console is not a pty, so the walk finds nothing and the helper falls back to ~100. Two facts shape the workaround: Claude Code syncs `.bashrc` *functions* into the `!` shell but not its top-level `export`s, so a `MEMO_WIDTH` export never reaches `! memo` and the default must be written in the function body; and `CLAUDECODE=1` is in Claude Code's own environment rather than `.bashrc`, so it is the reliable flag for a captured shell where a narrower value is wanted. **Set the pin to `window − ~4 − 2`, not the raw window**: Claude Code renders `!`-command output under a `└` tree prefix that indents it ~4 columns, so wrapping at the full width overflows and the terminal re-wraps it (a 156-column window wants ≈ 148). Adjust it after resizing.

That `└` indent applies to the detected path too, and the shared module subtracts only the 2-column gutter — it is tuned for tool-call output, which is where the skills render their tables. A `! memo` listing can therefore run a couple of columns wide. `memos.py` reads a `MEMO_WIDTH` environment variable ahead of detection for exactly this, the same way `github-status` reads `GHS_WIDTH`; in a plain terminal an export is enough, but the `!` shell never sees one, so fixing it there means the same in-function default Windows already uses.

## Commands installed on `PATH`

These are scripts in the dotfiles repo, each in a skill's `bin` directory that the install adds to `PATH`:

| Command | Directory | What it does |
|---|---|---|
| `dev-port <command> [args...]` | `~/.claude/skills/ports/bin` | Runs a dev server on the port the ports registry holds for the project |
| `worker <slug>` | `~/.claude/skills/worker/bin` | Starts a worker session for one request in its own git worktree; `worker --help` lists the options |

Each has a `.cmd` file beside its `sh` script, so the same command works in Git Bash, PowerShell and cmd. Add the directories with the `PATH` lines in the README's install blocks: they write the user `PATH` on Windows and `~/.zshrc` on macOS. `PATH_DIRS` in `claude/hooks/check-install.py` lists both directories, and the session-start check reports one that is missing from the session's own `PATH`. On Windows it also reads the saved user `PATH`, so it says when the directory is installed and only the session's `PATH` is older. On macOS it cannot tell the two apart.

A running process keeps the `PATH` it started with, and so does everything it starts, so `! worker` fails in a session that was already open. In a plain terminal, open a new one and start Claude Code from it.

On Windows, a session that runs in the remote-session tmux server inherits its `PATH` from the holder task, which starts at logon. Restarting that session, or opening another one, does not help: sign out of Windows and back in, which ends every session there. Measured 2026-12-27: a session opened the day after the user `PATH` changed still had the old one. Until then, use the skill (`/worker <slug>`) or the script's path, `! ~/.claude/skills/worker/bin/worker <slug>`.

## PowerShell `claude` wrapper

```powershell
function claude {
    $env:CLAUDE_CODE_DISABLE_TERMINAL_TITLE = "1"
    if ($args[0] -eq '--new') {
        & claude.cmd @($args[1..$args.Length])
    } else {
        & claude.cmd --continue @args
        if ($LASTEXITCODE -ne 0) { & claude.cmd @args }
    }
    if ($LASTEXITCODE -eq 0) { Clear-Host }
}
```

Same behavior as the bash version. PowerShell re-asserts its own title on each prompt render after Claude exits. On the Windows machine that runs the remote-session holder, use the function `install-shells.ps1` writes instead.

## PowerShell `memo` wrapper

```powershell
function memo {
    $py = "$HOME\.claude\skills\memo\memos.py"
    # PowerShell parses an unquoted `a, b` as an array and an unquoted backtick-n as a newline, so
    # either reaches here altered with nothing to show for it; refuse rather than file the changed text.
    foreach ($a in $args) {
        if ($a -is [array] -or ($a -is [string] -and $a -match '\p{Cc}')) {
            Write-Error "memo: quote the text - a comma or a backtick in unquoted words is rewritten by PowerShell: memo 'like, this'"
            return
        }
    }
    $w = if ($env:MEMO_WIDTH) { [int]$env:MEMO_WIDTH } else { [Math]::Max(40, $Host.UI.RawUI.WindowSize.Width - 2) }
    python $py page-or-add --width $w @args
}
```

Same as the bash `memo` — fast, model-free backlog access (`memo` to show the backlog, `memo <text>` to add) — except for two characters the bash half passes through unquoted. In argument mode PowerShell reads `a, b, c` as an array literal, so the commas vanish when `@args` flattens it, and it applies its own escapes, so a backtick followed by `n` arrives as a newline. Both used to exit 0 with a plausible memo holding the changed text. The loop refuses either case before anything is filed: a folded comma list reaches `$args` as one array element, and no unquoted word can hold a control character except through a backtick escape. Quote the text when it carries a comma or a backtick. Measured 2026-11-27 under pwsh 7.6.10 against a stub `python`: both cases are refused, while quoted text, `-v` and `--verbose`, square brackets, an em-dash, a bare number (which arrives as an integer, so the test is for an array rather than for anything that is not a string) and a call with no arguments all pass through. An `@`, a bare apostrophe, parentheses or braces are parse errors that stop the command before the function runs.

The Windows PowerShell 5.1 profile defines `claude` but not `memo`, so item 5 of the verification checklist fails there.

## Verification checklist

When setting up a new shell (e.g. WSL), verify:

1. **`claude` function exists** — `type claude` should show the function, not the binary path
2. **`deploy` function exists** — `type deploy`
3. **`build` function exists** — `type build`
4. **`publish` function exists** — `type publish`
5. **`memo` command exists** — `type memo`
6. **`notify` function exists** — `type notify`
7. **A real `python` on `PATH`** — `python -V`. Hooks invoke the bare name, never `python3`, because `python3` is an indirection on both platforms (bash shim on Windows, `xcode-select` dispatcher on macOS). A machine without it runs no hooks, silently. Measure that indirection from a script, not from a prompt: on Windows `command -v python3` answers `alias python3='python'` interactively, while a non-interactive `bash script.sh` calling `python3` resolves the bash shim above, which execs `python` and runs — so a prompt suggests a committed `python3` line is broken when it works.
8. **macOS only:** Apple ships no `python`, and the Command Line Tools `python3` is 3.9 — old enough that `str | None` annotations fail at import. Run `brew install python && ln -s /opt/homebrew/bin/python3 ~/.local/bin/python`, and check `~/.local/bin` is on `PATH`. See the README's [Python interpreter](../../README.md#python-interpreter) section.
9. **Deps for `notify`** — `python -c "import requests, dotenv"`. The Claude hooks themselves are stdlib-only, so this gates `notify`, not them.
10. **Symlinks intact** — `ls -la ~/.claude` should point to the claude-code-common repo's `claude/` directory
11. **Git hooks linked** — `git config --global core.hooksPath` should return `~/.git-hooks`
12. **`dev-port` and `worker` commands exist** — `command -v dev-port worker` should print a path for each
