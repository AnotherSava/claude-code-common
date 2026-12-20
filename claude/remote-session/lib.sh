#!/bin/sh
# What more than one script here has to agree on.
#
# Source it, then call what you need:
#
#     . "$(dirname -- "$0")/../lib.sh"
#     remote_session_load_config "$(dirname -- "$0")/../config.secret.env" || exit 1

# Sources config.secret.env into the caller's shell, failing loudly rather than half-configured.
#
# The config is transcrypt-encrypted in git and plaintext in the working tree. A checkout that was
# never unlocked holds base64 ciphertext instead, which `.` would happily source as nonsense — so
# that case is detected and named, because the repair ("run transcrypt here") is not guessable from
# whatever error the caller would hit three lines later.
remote_session_load_config() {
    remote_session_config="$1"

    if [ ! -f "$remote_session_config" ]; then
        echo "remote-session: no config at $remote_session_config" >&2
        return 1
    fi

    # transcrypt stores openssl's salted-base64 form, which always begins with this marker.
    if head -c 10 "$remote_session_config" | grep -q '^U2FsdGVkX1'; then
        echo "remote-session: $remote_session_config is still ciphertext — this checkout was never unlocked." >&2
        echo "remote-session: run transcrypt in it (see the /transcrypt skill), then retry." >&2
        return 1
    fi

    . "$remote_session_config"

    for remote_session_key in REMOTE_HOST REMOTE_USER REMOTE_DEVICE WSL_DISTRO WSL_PROJECT_ROOT REPO_WSL_PATH CLAUDE_EXE; do
        eval "remote_session_value=\${$remote_session_key:-}"
        if [ -z "$remote_session_value" ]; then
            echo "remote-session: $remote_session_key is missing from $remote_session_config" >&2
            return 1
        fi
    done
}

# The tmux session that keeps the holder's server alive. Defined here because four places need it —
# the holder that creates it, the two scripts that refuse to start anything without it, and the
# installer's proof that it came up — and renaming it anywhere else would leave the others checking
# for a session that no longer exists, reported as "the holder is down" while the holder runs.
# install.ps1 cannot source this file, so it reads the value out of this line.
REMOTE_SESSION_KEEPALIVE=_holder

# Whether the holder's tmux server is up. Every session must be created inside it: a server started
# from a connection hands every Windows process in it to that connection's job object, so sessions
# started any other way die at disconnect while looking perfectly healthy until then.
remote_session_holder_up() {
    tmux has-session -t "=$REMOTE_SESSION_KEEPALIVE" 2>/dev/null
}

# The machine each client attached to a session is sitting at, one line per client, `unknown` where
# the client recorded none. Takes the bare session name.
#
# The origin cannot be inferred, which is why every entry point has to state it. Measured 2026-09-22
# against one local client and one attached from the Mac: the tmux client variables, the WSL process
# ancestry and the client's own environment all separated those two, and none of them separated them
# BY MACHINE — client_termtype named the terminal emulator, the ancestry was token-identical, and
# windows/attach.cmd runs on this box the same cc-session.sh the Mac runs over ssh, so a second local
# terminal reproduces the remote's fingerprint byte for byte. The Windows side does see the two
# process trees apart, and has no identifier in common with a tmux client to join them by.
#
# One value covers a client attached before this convention shipped, one attached by driving tmux by
# hand, and one whose /proc entry could not be read. They belong together because none of them can be
# read as "somewhere else", and the caller refuses on all three.
remote_session_client_origins() {
    tmux list-clients -t "=$1" -F '#{client_pid}' 2>/dev/null | while read -r remote_session_client; do
        remote_session_origin=$(tr '\0' '\n' < "/proc/$remote_session_client/environ" 2>/dev/null | sed -n 's/^REMOTE_SESSION_ORIGIN=//p')
        printf '%s\n' "${remote_session_origin:-unknown}"
    done
}

# Creates a detached session at the calling terminal's size: remote_session_create <name> <directory>
# <command> [<fallback-cols> <fallback-rows>]. The fallback applies when there is no terminal, and
# with none given tmux uses its 80x24 default.
#
# With no client attached anywhere, tmux creates the window at its default size and relies on the
# attach to resize it. After a boot Claude has been seen still drawing at the creation width in a
# full-width pane, that first resize apparently lost on its way to claude.exe. Read with stty,
# which fails without a terminal: tput answers 80x24 there instead of failing, so a fallback keyed
# on it would never apply.
#
# A command that exits non-zero keeps its pane, and remote_session_clear_dead prints what it shows.
# Without that, a session created for a command Claude Code rejects (an argument it does not know, a
# directory it refuses) disappears the instant it appears, and the attach failing is all anyone sees.
# The hold is set by the pane on itself as it exits, never as a server-wide `remain-on-exit`: under
# any non-zero value tmux 3.4 keeps a pane whose pty closed before its exit status arrived
# (`server_destroy_pane`), and on 2026-10-15 that held a cleanly exited session open, dead and
# statusless, until it was killed by hand. With the option off, an ordinary exit destroys the pane at
# EOF whether or not the status ever arrives. It is added here rather than in the command itself
# because start-here.sh also runs that command outside any session pane, where an untargeted
# `set-option -p` would mark someone else's pane.
#
# A command that exits 0 writes the session's ended marker (remote_session_ended_marker) instead,
# and every create clears it, so the marker always describes the latest session under that name.
remote_session_create() {
    remote_session_create_marker=$(remote_session_ended_marker "$1")
    rm -f "$remote_session_create_marker"
    remote_session_create_marker=$(remote_session_quote "$remote_session_create_marker")
    remote_session_create_command="if { $3
}; then mkdir -p \"\$(dirname $remote_session_create_marker)\" && : > $remote_session_create_marker; else remote_session_status=\$?; tmux set-option -p remain-on-exit on; exit \"\$remote_session_status\"; fi"
    if remote_session_create_size=$(stty size 2>/dev/null) && [ -n "$remote_session_create_size" ]; then
        remote_session_create_cols=${remote_session_create_size#* } remote_session_create_rows=${remote_session_create_size% *}
    elif [ $# -ge 5 ]; then
        remote_session_create_cols=$4 remote_session_create_rows=$5
    else
        tmux new-session -d -s "$1" -c "$2" "$remote_session_create_command"
        return
    fi
    tmux new-session -d -s "$1" -x "$remote_session_create_cols" -y "$remote_session_create_rows" -c "$2" "$remote_session_create_command"
    remote_session_size_window "$1" "$remote_session_create_cols" "$remote_session_create_rows"
}

# Gives a detached session's window the size asked for: remote_session_size_window <name> <cols> <rows>.
#
# Under window-size `latest` a detached new-session ignores -x and -y while any client is attached
# anywhere, and takes the size of the most recently active one. Measured 2026-11-25 on tmux 3.4: a
# session asked for at 80x5 came up 1x1 while the newest client was a 1x1 agwinterm tab opened
# unselected, and minutes later one asked for at 120x40 came up 147x51, the Mac's size. resize-window
# sets the size and marks the window manual; unsetting that per-window override returns it to
# `latest`, which keeps the size until a client attaches and resizes it as before. cc-session.sh's
# tmux_draws_new_panes calls this too, since its probe at 1x1 cannot show the marker it looks for.
remote_session_size_window() {
    tmux resize-window -t "=$1:" -x "$2" -y "$3"
    tmux set-option -wu -t "=$1:" window-size
}

# Where a session that ended with exit 0 is recorded: remote_session_ended_marker <name>.
#
# A clean exit is someone ending the conversation on purpose — `/exit` typed on either machine, or
# the Claude Code Dashboard's idle close typing it — and a Mac tab that was asleep or had lost its
# transport when it happened never sees the exit. Its reconnect would otherwise recreate the session
# with `--continue` and bring the ended conversation back, so cc-session.sh reads this before it
# creates on a reconnect. A reboot or logoff is expected to kill the agent non-zero and write
# nothing, which keeps a tab that outlives a reboot coming back resuming. That is not measured: the
# claude.exe bundle exits 129 and 143 on SIGHUP and SIGTERM, but it also exits 0 in interactive mode
# when its stdio fails with EPIPE or EIO, which a logoff tearing the console down first could cause.
# The cost if so is a tab that closes instead of resuming, and a pick brings the conversation back.
remote_session_ended_marker() {
    printf '%s/claude-remote-session/ended/%s' "${XDG_STATE_HOME:-$HOME/.local/state}" "$1"
}

# Clears a session whose command failed and left its pane held: remote_session_clear_dead <name>
# <message-prefix>. Prints what the pane said, prefixed, and kills the session, so the caller's next
# step creates a fresh one. Every entry point that attaches to an existing session calls this first,
# or a held pane becomes a session that every later attach lands on, dead.
#
# Checked before attaching rather than right after creating, because a command rejected on startup
# takes longer to die than the next line takes to run — so a check on the create path always lost
# that race, while by the next attach the pane has long since settled.
#
# These two take `=name:`, the exact match with a window part. A bare name resolves by unique
# prefix when the exact session is absent, so a held dead `cc-proj-docs` would answer for a missing
# `cc-proj`; and `=name` alone is a pane target they do not resolve, which display-message reports
# as an empty value and exit 0, deciding every pane is alive.
#
# The capture starts at the scrollback (`-S -`). tmux writes the "Pane is dead" line by moving to the
# bottom row and feeding a line there, which scrolls the screen by one, so the pane's top line, the
# first line of the error, is in history by the time anyone looks. The measurement is in
# claude/learnings/wsl-tmux-from-git-bash.md, "A held dead pane keeps its first line in history".
remote_session_clear_dead() {
    if [ "$(tmux display-message -p -t "=$1:" '#{pane_dead}' 2>/dev/null)" = "1" ]; then
        tmux capture-pane -p -S - -t "=$1:" | sed "/^[[:space:]]*$/d;s/^/$2: /" >&2
        printf '%s: that session ended with the error above. Starting a new one.\n' "$2" >&2
        tmux kill-session -t "=$1"
    fi
}

# The tmux session name for a project path, given as a path relative to WSL_PROJECT_ROOT.
#
# One function because two scripts derive it and they must agree: cc-session.sh is handed a project
# by the picker, or by the Windows dashboard as a Windows path it reduces to the part below
# WSL_PROJECT_ROOT; start-here.sh works it out from the directory the shell is standing in, and a
# name that came out differently would leave the second script's session unreachable by the first.
#
# The whole relative path goes into the name, not just its last component. `claude` run in two
# projects' `docs` subdirectories would otherwise ask for the same session, and since a second run
# in one directory is refused, that collision would present as a refusal to start at all. A project
# at the top of the tree still comes out as `cc-<project>`.
#
# `.` and `:` become `_` because tmux rewrites them that way when it creates a session. A name that
# kept them would be stored under a different one, so every later `=name` lookup would miss it: the
# attach fails straight after the create, and the next run fails on a duplicate session.
remote_session_name() {
    printf 'cc-%s' "$(printf '%s' "$1" | tr '/.:' '-__')"
}

# Single-quotes its arguments for a shell command string this repo builds here and runs elsewhere —
# inside a tmux pane, or through `sh -c`. Each argument comes back with a trailing space, so the
# pieces concatenate without the caller tracking separators.
remote_session_quote() {
    for remote_session_argument; do printf "'%s' " "$(printf '%s' "$remote_session_argument" | sed "s/'/'\\\\''/g")"; done
}

# The command a newly created session runs: resume the conversation already in that directory, or
# start a fresh one where there is none to resume.
#
# Shared because two call sites must agree and did not. start-here.sh is the Windows machine's
# `claude` function and resumed; cc-session.sh is what the Mac's attach runs and launched the
# executable bare, so opening a project from the Mac began a new conversation while opening the same
# project on the Windows box came back to the old one. From the Mac that presents as the remote
# session having lost everything, with nothing on screen to say a second conversation now exists.
#
# `--continue` exits non-zero where the directory holds no conversation yet, which is an ordinary
# first run rather than a failure, so the fallback starts one.
#
# The fallback is not exec'd: remote_session_create wraps it so that a clean exit writes the ended
# marker and a failure holds the pane, and both need the shell to outlive it.
#
# The command also turns off Claude's own terminal-title writes, which would otherwise overwrite the
# status the Claude Code Dashboard puts in the tab on every render tick. The export has to be part of
# the command: tmux starts a pane with the server's environment plus only the variables its
# `update-environment` option names, so an export in the shell that ran `new-session` never reaches
# claude.exe. WSLENV has to name the variable too, because WSL passes a variable to a Windows child
# only when WSLENV lists it. `${WSLENV:-}` is left for the pane's shell to expand, keeping whatever
# the server already passes.
remote_session_resume_command() {
    remote_session_exe=$(remote_session_quote "$1")
    shift
    remote_session_args=$(remote_session_quote "$@")
    printf 'export CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1 WSLENV="CLAUDE_CODE_DISABLE_TERMINAL_TITLE:${WSLENV:-}"; %s --continue %s || %s %s' "$remote_session_exe" "$remote_session_args" "$remote_session_exe" "$remote_session_args"
}

# The mark in front of a session's status on a tab that is not on the Windows machine. It tells a
# remote session apart from a local one at a glance, and it tells the Mac's own dashboard which
# machine's row the tab names: `attention::resolve_row` in the tauri-dashboard repo reads a badged
# title against its synced rows only, so leaving one of these tabs marks the Windows session read
# rather than a same-named local one. Changing this symbol means changing `REMOTE_BADGE` in that
# repo's `src-tauri/src/terminal_title.rs` with it.
REMOTE_SESSION_BADGE='⇄'

# Attaches this terminal to a session, and blanks the terminal's title when tmux hands it back.
# Takes the bare session name and the machine the person is at, `windows` or `mac`.
#
# The tab title is how every attached terminal shows the session's status. The Claude Code
# Dashboard on the Windows machine writes the status into claude.exe's console, and it arrives in
# tmux as the pane's title. tmux passes a pane's title on to the terminals attached to it only with
# `set-titles` on, and it has to pass it verbatim: the dashboard reads the Windows tab title back to
# tell which session is on screen, and tmux's default title puts the session and window names in
# front of it, which leaves that reading matching nothing.
#
# A terminal on another machine gets the title with the badge in front. tmux cannot see
# REMOTE_SESSION_ORIGIN — a title format reads a client's flags but not its environment — so such a
# client is attached with the `active-pane` flag and the format checks for it. The flag's own effect
# is an active pane the client chooses independently, which does nothing in a session with one pane.
#
# tmux's status line is off. Each session holds one window running Claude, so the bar would only
# repeat the session name and a clock beneath Claude's own interface, and take a row from it to do so.
#
# Every option here is set on every attach rather than when the holder starts the server, because the
# holder runs from a copy that only the installer refreshes, and re-running the installer kills every
# session.
#
# The title is blanked afterwards because Windows Terminal keeps the last title a program set once
# that program exits. tmux asks for the title from before the attach to be restored, and Windows
# Terminal ignores the request. A tab left at a prompt after a detach would otherwise keep naming the
# session, and the dashboard would read that tab as the session being on screen.
remote_session_attach() {
    tmux set-option -g status off
    tmux set-option -g set-titles on
    tmux set-option -g set-titles-string "#{?#{m:*active-pane*,#{client_flags}},$REMOTE_SESSION_BADGE #T,#T}"

    remote_session_attach_status=0
    if [ "$2" = windows ]; then
        tmux attach-session -t "=$1" || remote_session_attach_status=$?
    else
        tmux attach-session -f active-pane -t "=$1" || remote_session_attach_status=$?
    fi
    printf '\033]0;\007'
    return "$remote_session_attach_status"
}

# The path of a directory relative to WSL_PROJECT_ROOT; fails, printing nothing, when it lies outside.
# The one containment test: each caller decides what a directory outside the root gets, since
# start-here.sh names its session after the basename and cc-session.sh refuses it.
remote_session_relative() {
    case "$1" in
        "$WSL_PROJECT_ROOT"/*) printf '%s' "${1#"$WSL_PROJECT_ROOT"/}" ;;
        *) return 1 ;;
    esac
}

# Whether a project name survives the trip to the Windows machine. The name is data travelling
# through the Windows sshd's cmd.exe, and no quoting makes data safe there: `a b` arrives as `a`,
# silently, and the session opens on the wrong directory. Measured rather than assumed. So each Mac
# caller that puts a name in a remote command refuses anything outside this set first.
# skills/shared/remote_tab.py leans on the same restriction: it flattens a tab's argv to words, which
# recovers the project only because a name cannot hold one. The Mac dashboard refuses the same set
# (`attach_name_ok` in its sync.rs), so a change here changes that copy too.
remote_session_name_survives() {  # <project>
    case $1 in
        *[!A-Za-z0-9._/-]*) return 1 ;;
    esac
}

# Prints the remote command that runs wsl/cc-session.sh for <project> from the Mac; a caller appends
# the mode and trailing word. The checkout is the same repo on both machines, so the far side runs
# its own copy. Keeping the command to bare tokens is what makes it survive cmd.exe, the Windows
# sshd's default shell. The `mac` is the origin: only a Mac caller runs this, so it is the one place
# that knows the person is not at the Windows keyboard, and `claude` over there reads it back off
# the client and attaches alongside rather than refusing.
remote_session_far_command() {  # <project>
    printf 'wsl -d %s -- %s/claude/remote-session/wsl/cc-session.sh %s mac' "$WSL_DISTRO" "$REPO_WSL_PATH" "$1"
}
