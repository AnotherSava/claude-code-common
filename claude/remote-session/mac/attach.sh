#!/bin/sh
# Opens the Windows box's Claude session for one project in this terminal, and opens it again when
# the transport under it dies.
#
# Usage: attach.sh <project> [<start-token>]
#
# The start token is a file pick-session.py writes just before it opens the tab, and the first pass
# deletes it. It is how this script tells a person's pick from agterm restoring the tab, which runs
# the same command line again: by then the token it names is gone. A pick creates the session even
# where its last agent ended on purpose; a restore and every reconnect leave such a session ended
# (wsl/cc-session.sh, on its `start` and `resume`).
#
# Safe to run while a Windows terminal is attached to the same session — tmux takes both clients at
# once, which is the whole reason the design is tmux rather than `claude --bg` + `claude attach`.
# Both clients then draw at the size of whichever was used last (tmux's `window-size latest`), and a
# reconnect is another attach, so the Windows window takes this Mac's size again each time, with
# nobody here to have asked for it.
#
# Nothing keeps the connection alive, and nothing could: a sleeping laptop runs no process and sends
# no packet. What the loop adds is a deadline and another attempt. Measured 2026-10-03: the Mac
# slept on battery at 08:26:52 and neither end was asking the other for anything — `ssh -G` reported
# serveraliveinterval 0, the far side's sshd clientaliveinterval 0, the kernel's keepidle two hours
# — so three sockets sat until TCP timers reaped them between 1h15m and 6h34m later, every one of
# them while the laptop was still asleep. tmux on the far side held all three sessions and all three
# agents throughout; only the transport had died, and the tabs sat at a press-any-key prompt.
#
# This no longer `exec`s into ssh, which has one consequence worth knowing before changing it back:
# the tab's foreground process is now this shell for the tab's whole life, because agterm names a
# pane by its process group leader and for a `--command` pane that resolves to this script, never to
# its ssh child. Two readers act on that. pick-session.py matches this script's own argv, so a
# reconnect gap cannot make the chord open a second tab onto a session that is already open. And the
# Claude Code Dashboard's `terminals::agterm_facts::occupant` must read a shell running a script as
# a program rather than as an idle prompt, or `person_verdict` refuses every observation these tabs
# produce and cross-machine attention tracking stops.

set -eu

# The token is consumed before anything here can exit, so no early failure leaves it for a restore
# to find and run as a pick.
mode=resume
if [ -n "${2:-}" ] && [ -f "$2" ]; then
    rm -f "$2"
    mode=start
fi

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
. "$here/../lib.sh"
remote_session_load_config "$here/../config.secret.env" || exit 1

project=${1:-}
if [ -z "$project" ]; then
    echo "usage: attach.sh <project> [<start-token>]" >&2
    exit 2
fi

# The project name is data travelling through the Windows sshd's cmd.exe, and no quoting makes data
# safe there: `a b` arrives as `a`, silently, and the session opens on the wrong directory. Measured
# rather than assumed. So anything outside the set that survives is refused here, at the boundary,
# rather than half-working further in. pick-session.py's tab match leans on the same restriction: it
# flattens a tab's argv to words, which recovers the project only because a name cannot hold one.
# The Mac dashboard refuses the same set before it runs this (`attach_name_ok` in its sync.rs), so
# a change here changes that copy too.
case $project in
    *[!A-Za-z0-9._/-]*)
        echo "attach: '$project' has a character that does not survive the Windows shell, so it" >&2
        echo "attach: cannot be reached from here. Start it on that machine instead — 'claude' in" >&2
        echo "attach: the folder, which passes nothing through that boundary." >&2
        exit 1
        ;;
esac

# How long an attempt must last to count as having held a real session. Above ConnectTimeout, and
# far below the 75s a keepalive teardown adds to any attach that was actually up, so the two cannot
# be mistaken for each other.
LIVE_SECS=25
FIRST_WAIT=5    # seconds before the first retry
MAX_WAIT=60     # the backoff stops doubling here; an attempt is one ssh connect, cheap even for days

# The tab's title is the far machine's, forwarded by tmux (see remote_session_attach in lib.sh). A
# dead transport stops that forwarding and leaves the last status sitting on the tab — a question
# nobody can answer through it any more. What is written here keeps the badge, which is still true,
# and drops the status glyph, which is not: the dashboard's `terminal_title::parse_title` wants one
# of its own glyphs after the badge, so this names no row, and leaving the tab can no longer mark
# the other machine's unread answer as read.
tab_title() {
    printf '\033]0;%s %s · %s\007' "$REMOTE_SESSION_BADGE" "$project" "$1"
}

# ssh restores the termios settings it changed but never leaves tmux's alternate screen, so without
# this the tab keeps the agent's last frame and every line below lands inside it, where it reads as
# live output from the session. Focus reporting is left on the same way, and the terminal then sends
# a focus-in sequence on every return to the tab, which the tty echoes as `^[[I` under the status.
plain_screen() {
    printf '\033[?1049l\033[?1004l'
}

# The reconnect status is one block redrawn in place on every attempt, its last line a countdown, so
# what matters is always the bottom of the tab rather than scrolled away under repeats of itself.
# status_rows is how many rows the header and detail took on screen, for the cursor to climb back
# over; 0 means nothing is drawn, and anything printed after a drawing must call status_end first so
# the next drawing cannot overwrite it.
status_rows=0
if [ -t 2 ]; then
    c_head=$(printf '\033[33m') c_dim=$(printf '\033[2m') c_off=$(printf '\033[0m')
else
    c_head= c_dim= c_off=
fi

rows_of() {  # <text> — the rows it fills at the tab's current width
    n=${#1}
    [ "$n" -gt 0 ] || n=1
    echo $(( (n + cols - 1) / cols ))
}

status_draw() {  # <header> <detail, possibly several lines or empty>
    # tput finds the terminal through stderr, the only one of its outputs a command substitution
    # leaves on the tab; pointed anywhere else it answers terminfo's 80 whatever the width.
    cols=$(tput cols 2>/dev/tty) || cols=80
    [ "$status_rows" -eq 0 ] || printf '\r\033[%dA\033[J' "$status_rows" >&2
    printf '%s%s%s\n' "$c_head" "$1" "$c_off" >&2
    status_rows=$(rows_of "$1")
    if [ -n "$2" ]; then
        while IFS= read -r line; do
            printf '%s  %s%s\n' "$c_dim" "$line" "$c_off" >&2
            status_rows=$((status_rows + $(rows_of "  $line")))
        done <<EOF
$2
EOF
    fi
}

# Known gap: status_rows does not count the draft row mac/reconnect-wait.py leaves under the
# countdown, so a refusal after a countdown with a draft (the `*` case, or 255 while unsettled)
# writes the check's stderr over that row without clearing it, and a short line leaves the tail of
# the draft showing.
status_end() {
    [ "$status_rows" -eq 0 ] || printf '\n' >&2
    status_rows=0
}

# What the check wrote to stderr that nothing has shown yet. A retried failure shows it inside the
# status block instead, so this runs only where the loop goes on to attach or stops, which the
# `case $status` below decides and nothing else re-derives.
flush_check_err() {
    status_end
    [ -z "$check_err" ] || printf '%s\n' "$check_err" >&2
    check_err=
}

# Everything typed while there was nothing to type into. The tty queued it and the next attempt's
# raw mode does not discard it, so it would be delivered into the agent on reconnect — into a
# session that, on 2026-10-03, had been parked on an unanswered question since 08:24. There is no
# POSIX shell verb for TCIFLUSH; a failure here only means those keystrokes arrive, which is what
# happens today, so it is tolerated rather than fatal. It runs before the next check, so keys typed
# while that check waits out its connect timeout are not dropped: echo is off then, and they reach
# the agent unseen if the attach that follows succeeds.
drop_typed_input() {
    /usr/bin/python3 -c 'import sys, termios; termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)' 2>/dev/null || true
}

# ServerAlive* is a deadline, not a keepalive. Nothing is sent while the Mac is asleep; what they
# buy is that a transport which died during that sleep is noticed within 75s of waking instead of
# hours later, the probe deadline being absolute against a clock that ran through the suspend.
# They are set here rather than in ~/.ssh/config, which is per-machine and unversioned while this
# file is shared by both checkouts, and because tearing a connection down after 75s of silence is
# right for one a person is watching and wrong for every other ssh to this host.
ssh_opts="-o ServerAliveInterval=15 -o ServerAliveCountMax=4 -o ConnectTimeout=10"

# The checkout is the same repo on both machines, so the far side runs its own copy of this
# script's sibling. Keeping the remote command to bare tokens is what makes it survive cmd.exe,
# which is the Windows sshd's default shell.
# The `mac` is the origin: this script only ever runs on the Mac, so it is the one place that
# knows the person is not at the Windows keyboard. `claude` over there reads it back off the
# client and attaches alongside rather than refusing.
cc_session="wsl -d $WSL_DISTRO -- $REPO_WSL_PATH/claude/remote-session/wsl/cc-session.sh $project mac"

# Every agtermctl call aimed at this tab goes through here, so all of them reach the same instance.
# agterm gives each pane its instance's socket in AGTERM_SOCKET, which agtermctl never reads: left
# to itself it resolves a default path that can belong to another instance. The addressing goes
# after the caller's arguments because `split command` is a subcommand of `split` and takes its
# options after its own name.
agterm_tab() {  # <session subcommand> [<argument>...]
    agtermctl session "$@" --target "$AGTERM_SESSION_ID" ${AGTERM_SOCKET:+--socket "$AGTERM_SOCKET"}
}

if [ -n "${AGTERM_SESSION_ID:-}" ]; then
    # cmd+d in this tab opens a shell on the same machine in the project's directory, rather than a
    # local one. agterm runs the line as argv with no shell, which the project check above keeps safe;
    # the split's ssh ends with the split, so it gets the attach's deadline but not its reconnect loop.
    # cc-session.sh opens that shell, so a directory that is gone is refused as it is for the session;
    # `wsl --cd` would open the shell in `/` instead and still exit 0.
    # An agterm too old for the command only loses that, so it is reported and the attach goes on.
    agterm_tab split command "/usr/bin/ssh -t $ssh_opts $REMOTE_USER@$REMOTE_HOST $cc_session resume shell" >/dev/null 2>&1 \
        || echo "attach: could not point this tab's cmd+d at $REMOTE_HOST" >&2
fi

stop=0
trap 'stop=1' INT TERM
exec 3>&1  # the check's stdout, kept on the terminal while its stderr is captured

# What the person types under the countdown (mac/reconnect-wait.py), kept across attempts until an
# attach places it.
draft_file=$(mktemp "${TMPDIR:-/tmp}/remote-session-draft.XXXXXX")

# Where every unplaced draft goes, from keep_draft and from place_draft's refused paste.
draft_to_clipboard() {
    /usr/bin/pbcopy <"$draft_file"
    : >"$draft_file"
}

# An unplaced draft has no other copy, so every way out keeps it: the EXIT trap covers each exit, and
# the 0|5 case calls this before the tab close that kills the script before the trap can run.
keep_draft() {
    [ -s "$draft_file" ] || return 0
    printf 'attach: your draft, not sent (it is on the clipboard):\n%s\n' "$(cat "$draft_file")" >&2
    draft_to_clipboard
}
trap 'keep_draft; rm -f "$draft_file"' EXIT

# Puts the draft into the session's prompt, unsent, just before the attach shows it. The far side
# refuses while the agent is mid-turn or waits on a question (wsl/cc-session.sh `paste` lists the
# glyphs), or before the session exists, since a reconnect creates it only in the attach that
# follows. A refused draft goes on the clipboard, and agterm shows a panel over the session saying
# so: the attach covers anything printed here within the second, and the panel stays over it. The
# script reaches the far side on stdin, because cmd.exe, the Windows sshd's shell, mangles anything
# carried in the command line.
place_draft() {
    [ -s "$draft_file" ] || return 0
    paste_err=$(ssh -T $ssh_opts "$REMOTE_USER@$REMOTE_HOST" "$cc_session $mode paste" <"$draft_file" 2>&1) && { : >"$draft_file"; return 0; }
    draft_to_clipboard
    why=$(printf '%s\n' "$paste_err" | tail -n 1 | tr -d '\000-\037' | cut -c 1-200)
    if [ -n "${AGTERM_SESSION_ID:-}" ]; then
        agterm_tab hud open "Draft not placed: it is on the clipboard" --detail "${why:-no reason given}" \
            --position top-center --hide-after 15 >/dev/null 2>&1 || true
    else
        printf 'attach: draft not placed (%s); it is on the clipboard\n' "${why:-no reason given}" >&2
    fi
}

# No lost connection is retried until this tab has held a live session (a holder that is down is,
# from the first pass, since it clears by itself). After a pick, the picker's own inventory
# ssh reached that machine seconds ago, so a failure here is news and is reported rather than
# retried. After an agterm restore no picker ran and the last contact may be days old, so the
# failure is not news there; the tab still waits for cmd+shift+r, because not retrying is also
# what keeps a refused key, a changed host key and a renamed WSL distro from becoming a loop, all
# three of which exit 255 exactly as a dropped link does — `wsl -d <missing>` was measured at 255
# through this same chain, so 255 is not ssh's own code alone.
settled=0
fails=0
wait_secs=$FIRST_WAIT

while [ "$stop" -eq 0 ]; do
    # Every attempt creates the session when it is not running, reconnects included, so a tab that
    # outlives a reboot of the far machine comes back resuming the directory's conversation. Only
    # a session whose agent exited 0 stays ended on a resume; cc-session.sh then exits 5 and the
    # tab closes below.
    remote="$cc_session $mode"

    # Asked first without a terminal, because the Windows sshd returns 0 for every remote exit once
    # ssh allocates one (cc-session.sh's header has the measurement). This run's status is the only
    # place a refusal can be read; the attach below can only say whether the transport held.
    status=0
    # -T for the same reason, against a config that asks for a terminal; the ServerAlive deadline so a
    # transport that dies mid-check is noticed as it would be under the attach.
    # Its stderr is captured so that a failure the loop will retry shows inside the status block
    # instead of piling up above it; flush_check_err prints it everywhere else.
    check_err=$(ssh -n -T $ssh_opts "$REMOTE_USER@$REMOTE_HOST" "$remote check" 2>&1 1>&3) || status=$?
    # Echo has been off since the countdown, so keys typed while this check waited out its connect
    # timeout could not move the cursor off the block. It comes back on before the attach, whose ssh
    # restores whatever it found on the way out.
    stty echo 2>/dev/null || true

    # A pick stays a start until a pass gets as far as the attach: one that waited out a down holder
    # has still created nothing, so the person's pick must not turn into a resume behind it.
    if [ "$status" -eq 0 ]; then
        flush_check_err
        place_draft
        began=$(date +%s)
        ssh -t $ssh_opts "$REMOTE_USER@$REMOTE_HOST" "$remote" || status=$?
        [ $(( $(date +%s) - began )) -lt "$LIVE_SECS" ] || { settled=1; fails=0; wait_secs=$FIRST_WAIT; }
        plain_screen
        mode=resume
    fi

    case $status in
        0|5)
            # 0 is a detach, or a session that ended under the client — both of which mean stop,
            # and both measured on the far side's tmux 3.4 rather than read from its source, since
            # the whole loop turns on them: a client detached with `detach-client`, which is the
            # same MSG_DETACH that Ctrl-b d sends, exits 0, and so does one whose session is killed
            # under it. The attach's other failures reach here as 0 too, the terminal having eaten
            # their status, so they close the tab the same way. 5 is the check finding the session
            # ended on purpose while this tab could not see it. After a 0 from an attach that
            # reached tmux, remote_session_attach has already blanked the title on its way out; a 5
            # skipped the attach and leaves the title as it was, which on a first pass is whatever
            # agterm or the shell set.
            # The tab closes with it, so a session the far side ended (the agent exiting, or a
            # `tmux kill-session` there) leaves no press-any-key prompt behind here. The close
            # kills this script before agtermctl returns — measured 2026-10-15 — so nothing placed
            # after it runs inside agterm; the exit only covers a run outside agterm, where there
            # is no session to close.
            flush_check_err
            keep_draft
            [ -z "${AGTERM_SESSION_ID:-}" ] || agterm_tab close >/dev/null 2>&1 || true
            exit 0
            ;;
        4)
            # The one refusal that clears without a person, so it is retried from the first pass.
            ;;
        6|7)
            # 6: tmux over there no longer draws new panes; 7: it does, but this session never drew.
            # A restart stops the agents it covers, all of them or this one, and resumes them, so it
            # is the person's call and never made unasked. A yes restarts, which returns once the
            # sessions are back, and goes straight round to attach; a restart whose holder did not
            # come back exits 4 and waits like one. Anything else stops as any other refusal does.
            # The blank line parts the question from the login banner above it.
            printf '\n' >&2
            flush_check_err
            # An icon in the glyph's place, for a tab strip to show the stop at a glance. ❌ is
            # outside the dashboard's own glyphs (`terminal_title::status_from_glyph`), so this
            # still names no row, for the reason tab_title gives; one of those glyphs here would.
            printf '\033]0;%s ❌ %s\007' "$REMOTE_SESSION_BADGE" "$project"
            drop_typed_input
            if [ "$status" -eq 6 ]; then
                printf '\nRestart tmux on %s now? [y/N] ' "$REMOTE_HOST" >&2
            else
                printf '\nRestart the %s session now? [y/N] ' "$project" >&2
            fi
            read -r answer </dev/tty || answer=
            case $answer in
                y|Y|yes|YES)
                    restart_status=0
                    ssh -n -T $ssh_opts "$REMOTE_USER@$REMOTE_HOST" "$remote restart" || restart_status=$?
                    case $restart_status in
                        0) continue ;;
                        # The holder is down, whichever restart ran, so the tab waits as for a
                        # check's 4; the check's own lines are spent, having been shown above.
                        4) status=4 check_err= ;;
                        *)
                            printf '\nThe restart failed with status %s. The lines above say why.\n' "$restart_status" >&2
                            exit "$restart_status"
                            ;;
                    esac
                    ;;
                *)
                    printf '\nNot restarted. Close this tab, then press cmd+shift+r to try again.\n' >&2
                    exit "$status"
                    ;;
            esac
            ;;
        255)
            if [ "$settled" -eq 0 ]; then
                flush_check_err
                tab_title "not connected"
                printf '\nattach: could not open %s on %s — the lines above say why. Close this tab,\n' "$project" "$REMOTE_HOST" >&2
                printf 'attach: then cmd+shift+r to try again.\n' >&2
                exit "$status"
            fi
            ;;
        *)
            flush_check_err
            tab_title "refused"
            printf '\nattach: the far side refused with status %s — the lines above say why. Close\n' "$status" >&2
            printf 'attach: this tab, then cmd+shift+r.\n' >&2
            exit "$status"
            ;;
    esac

    fails=$((fails + 1))
    [ "$fails" -gt 1 ] || since=$(date +%H:%M)
    tab_title "reconnecting"
    where="$REMOTE_SESSION_BADGE $project @ $REMOTE_HOST"
    if [ "$status" -eq 4 ]; then
        status_draw "$where — its session holder is down" "$check_err"
    elif [ "$fails" -eq 1 ]; then
        status_draw "$where is unreachable" "$check_err"
    else
        # A machine that is away and a fault that will never clear (a changed host key, a renamed
        # WSL distro) both exit 255, so the header claims neither; the ssh line under it tells them
        # apart.
        status_draw "$where — unreachable since $since" "$check_err"
    fi

    # The countdown and the draft line under it, which take the keyboard for the wait and give echo
    # back off: it stays off through the next check, so a key pressed then cannot push the block off
    # the rows the next drawing climbs back over. The helper exits 130 on Ctrl-C, which `|| :` keeps
    # from ending the script under `set -e`; the INT trap has set stop by then.
    stty -echo 2>/dev/null || true
    /usr/bin/python3 "$here/reconnect-wait.py" --tab "${AGTERM_SESSION_ID:-none}" \
        --attempt $((fails + 1)) --seconds "$wait_secs" --draft "$draft_file" || :
    # The attempt itself can take ConnectTimeout, which a countdown frozen at 1s would misreport.
    [ "$stop" -ne 0 ] || printf '\r\033[K  attempt %d…' $((fails + 1)) >&2
    wait_secs=$((wait_secs * 2))
    [ "$wait_secs" -le "$MAX_WAIT" ] || wait_secs=$MAX_WAIT
    drop_typed_input
done

# The countdown is no longer true once stopped, so it goes rather than stays above the notice, and
# the draft row under it with it. An unplaced draft is printed by keep_draft on the way out.
stty echo 2>/dev/null || true
[ "$status_rows" -eq 0 ] || printf '\r\033[J' >&2
tab_title "stopped"
printf '\nattach: stopped reconnecting. Close this tab, then cmd+shift+r to open %s again.\n' "$project" >&2
exit 130
